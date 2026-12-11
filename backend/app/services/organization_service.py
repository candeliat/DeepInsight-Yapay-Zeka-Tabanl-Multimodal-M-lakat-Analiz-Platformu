"""
Kurum (tenant) yönetimi: kurum oluşturma, üyelik, davet kodu, denetim kaydı.

Tüm tablolara service_role ile erişilir (bkz. sql/006_organizations.sql: RLS
açık, politika yok). Yetki kontrolü bu modülde değil, çağıran route'larda
`require_org_role` ile yapılır — bu modül "kim ne yapabilir"i bilmez.
"""
import logging
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.database import run, aw, supabase

logger = logging.getLogger(__name__)


class QuotaExceededError(Exception):
    pass


def _db():
    if not supabase:
        raise RuntimeError("Supabase client is not initialized")
    return supabase


_INVITE_CODE_RE = re.compile(r"[A-Za-z0-9_-]{4,64}")


def _new_invite_code() -> str:
    return secrets.token_urlsafe(6)


async def _find_user_id_by_email(email: str) -> Optional[str]:
    """profiles üzerinden tek sorgu (önceden tüm kullanıcılar Auth'tan sayfa sayfa listeleniyordu)."""
    target = email.strip().lower()
    rows = (await run(_db().table("profiles").select("id, email").ilike("email", target))).data or []
    # ilike'ta _ ve % joker karakterdir: tam eşleşme yine de burada doğrulanır.
    return next((str(r["id"]) for r in rows if (r.get("email") or "").strip().lower() == target), None)


async def create_organization(name: str, created_by: str, admin_email: Optional[str] = None) -> Dict[str, Any]:
    admin_user_id = created_by
    if admin_email:
        admin_user_id = await aw(_find_user_id_by_email(admin_email))
        if not admin_user_id:
            raise ValueError(f"'{admin_email}' e-postasıyla kayıtlı kullanıcı bulunamadı.")

    result = (await run(_db().table("organizations").insert({
        "name": name.strip(),
        "invite_code": _new_invite_code(),
        "created_by": created_by,
    })))
    if not result.data:
        raise RuntimeError("Kurum oluşturulamadı")
    org = result.data[0]

    (await run(_db().table("memberships").insert({
        "org_id": org["id"], "user_id": admin_user_id, "role": "org_admin",
    })))
    await log_audit(created_by, org["id"], "org.create", "organization", org["id"])
    return org


async def list_user_orgs(user_id: str) -> List[Dict[str, Any]]:
    memberships = (await run(_db().table("memberships").select("org_id, role, share_progress").eq("user_id", user_id))).data or []
    if not memberships:
        return []
    org_ids = [m["org_id"] for m in memberships]
    orgs = (await run(_db().table("organizations").select("id, name, created_at").in_("id", org_ids))).data or []
    by_org = {m["org_id"]: m for m in memberships}
    return [
        {**org, "role": by_org[org["id"]]["role"], "share_progress": bool(by_org[org["id"]].get("share_progress"))}
        for org in orgs
    ]


async def get_membership(org_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    result = (
        (await run(_db().table("memberships").select("*").eq("org_id", org_id).eq("user_id", user_id)))
    )
    return result.data[0] if result.data else None


async def get_organization(org_id: str) -> Optional[Dict[str, Any]]:
    result = (await run(_db().table("organizations").select("*").eq("id", org_id)))
    return result.data[0] if result.data else None


async def join_by_invite_code(user_id: str, invite_code: str) -> Dict[str, Any]:
    invite_code = invite_code.strip()
    # Kodlar token_urlsafe ile üretilir. Başka karakter içeren girdi veritabanına gitmez: Supabase'in
    # güvenlik duvarı SQL'e benzeyen sorguları kesip beklenmedik yanıt veriyordu (500).
    if not _INVITE_CODE_RE.fullmatch(invite_code):
        raise ValueError("Geçersiz davet kodu")
    result = (await run(_db().table("organizations").select("id, name, created_at").eq("invite_code", invite_code)))
    if not result.data:
        raise ValueError("Geçersiz davet kodu")
    org = result.data[0]

    if not await get_membership(org["id"], user_id):
        (await run(_db().table("memberships").insert({
            "org_id": org["id"], "user_id": user_id, "role": "candidate",
        })))
        await log_audit(user_id, org["id"], "member.join", "user", user_id)
    return org


async def list_members(org_id: str) -> List[Dict[str, Any]]:
    result = (await run(_db().table("memberships").select("user_id, role, share_progress, group_id, created_at").eq("org_id", org_id)))
    return result.data or []


async def set_share_progress(org_id: str, user_id: str, share: bool) -> bool:
    """Öğrencinin bu kurumla ilerleme paylaşım rızası (yalnızca kendisi değiştirebilir)."""
    if not await get_membership(org_id, user_id):
        raise ValueError("Bu kurumun üyesi değilsiniz")
    (await run(_db().table("memberships").update({"share_progress": share}).eq("org_id", org_id).eq("user_id", user_id)))
    await log_audit(user_id, org_id, "member.share_progress", "user", user_id, {"share_progress": share})
    return share


async def update_settings(actor_id: str, org_id: str, name: Optional[str], quota: Optional[int], clear_quota: bool,
                          rubric: Optional[Dict[str, int]] = None, clear_rubric: bool = False) -> Dict[str, Any]:
    changes: Dict[str, Any] = {}
    if name is not None:
        changes["name"] = name.strip()
    if clear_quota:
        changes["monthly_interview_quota"] = None
    elif quota is not None:
        changes["monthly_interview_quota"] = quota
    if clear_rubric:
        changes["rubric"] = None
    elif rubric is not None:
        changes["rubric"] = rubric
    if not changes:
        raise ValueError("Güncellenecek alan yok")
    result = (await run(_db().table("organizations").update(changes).eq("id", org_id)))
    if not result.data:
        raise ValueError("Kurum bulunamadı")
    await log_audit(actor_id, org_id, "org.settings_update", "organization", org_id, changes)
    return result.data[0]


async def _count_admins(org_id: str) -> int:
    result = (await run(_db().table("memberships").select("user_id").eq("org_id", org_id).eq("role", "org_admin")))
    return len(result.data or [])


async def update_member_role(actor_id: str, org_id: str, user_id: str, role: str) -> Dict[str, Any]:
    current = await get_membership(org_id, user_id)
    if not current:
        raise ValueError("Üye bulunamadı")
    if current["role"] == "org_admin" and role != "org_admin" and await _count_admins(org_id) <= 1:
        raise PermissionError("Kurumun son yöneticisinin rolü değiştirilemez")

    (await run(_db().table("memberships").update({"role": role}).eq("org_id", org_id).eq("user_id", user_id)))
    await log_audit(actor_id, org_id, "member.role_change", "user", user_id, {"role": role})
    return {"user_id": user_id, "role": role}


async def remove_member(actor_id: str, org_id: str, user_id: str) -> None:
    current = await get_membership(org_id, user_id)
    if not current:
        raise ValueError("Üye bulunamadı")
    if current["role"] == "org_admin" and await _count_admins(org_id) <= 1:
        raise PermissionError("Kurumun son yöneticisi çıkarılamaz")

    (await run(_db().table("memberships").delete().eq("org_id", org_id).eq("user_id", user_id)))
    await log_audit(actor_id, org_id, "member.remove", "user", user_id)


async def rotate_invite_code(actor_id: str, org_id: str) -> str:
    code = _new_invite_code()
    (await run(_db().table("organizations").update({"invite_code": code}).eq("id", org_id)))
    await log_audit(actor_id, org_id, "org.invite_rotate", "organization", org_id)
    return code


async def check_interview_quota(org_id: str) -> None:
    """
    Kurumun bu ayki mülakat sayısı `monthly_interview_quota`'ya ulaştıysa
    QuotaExceededError fırlatır. Kota null ise sınırsızdır. LLM maliyetini
    kurum bazında sınırlamak için `/interview/start` öncesinde çağrılır.
    """
    org = await get_organization(org_id)
    if not org:
        raise ValueError("Kurum bulunamadı")
    quota = org.get("monthly_interview_quota")
    if quota is None:
        return

    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
    used = (
        (await run(_db().table("interviews").select("id", count="exact")
        .eq("org_id", org_id).gte("created_at", month_start)))
    ).count or 0
    if used >= quota:
        raise QuotaExceededError(f"Kurumun aylık mülakat kotası doldu ({used}/{quota}).")


async def log_audit(
    actor_id: str,
    org_id: Optional[str],
    action: str,
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> None:
    """Best-effort: denetim kaydı yazılamazsa asıl işlemi ASLA engellemez."""
    try:
        (await run(_db().table("audit_log").insert({
            "actor_id": actor_id,
            "org_id": org_id,
            "action": action,
            "target_type": target_type,
            "target_id": target_id,
            "meta": meta or {},
        })))
    except Exception:
        logger.warning("[organization_service] Denetim kaydı yazılamadı (action=%s).", action, exc_info=True)
