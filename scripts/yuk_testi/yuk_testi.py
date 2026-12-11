"""Yük testi: N sanal aday aynı anda tam bir yazılı mülakat yapar. Yerel API + test veritabanı.

Gerçek yapay zekâ sağlayıcısını yormamak için API sahte LLM'e yönlendirilir (sahte_llm.py; süreler
canlıdaki llm_usage ölçümlerine yakın). Geçici aday hesapları açılır, iş bitince silinir.

  cd scripts/yuk_testi && python -m uvicorn sahte_llm:app --port 8999
  cd backend && LLM_BASE_URL=http://127.0.0.1:8999/v1 LLM_API_KEY=sahte RATE_LIMIT_IP_PER_MINUTE=1000000 \
      python -m uvicorn app.main:app --port 8123
  python scripts/yuk_testi/yuk_testi.py 5 10 25 50   (aşama başına eşzamanlı aday sayıları)
"""
import asyncio, json, random, statistics, sys, time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx  # noqa: E402
from check_authorization import World, load_test_env  # noqa: E402

API = "http://127.0.0.1:8123"
THINK = (2.0, 6.0)  # cevap yazma süresi (gerçekte ~1 dk; testte sıkıştırıldı)
DASHBOARD = ["/api/v1/users/me", "/api/v1/interview/me", "/api/v1/progress/me", "/api/v1/notifications/me",
             "/api/v1/organizations/me", "/api/v1/assignments/me", "/api/v1/pilot/me"]


class Stats:
    def __init__(self):
        self.t = defaultdict(list); self.err = defaultdict(list)

    def add(self, name, secs, ok, detail=""):
        self.t[name].append(secs)
        if not ok:
            self.err[name].append(detail[:90])


async def candidate(client, token, st: Stats, start_gate):
    h = {"Authorization": f"Bearer {token}"}
    await start_gate.wait()
    await asyncio.sleep(random.uniform(0, 3))  # herkes aynı milisaniyede gelmez
    t0 = time.perf_counter()
    rs = await asyncio.gather(*[client.get(p, headers=h) for p in DASHBOARD], return_exceptions=True)
    bad = [str(getattr(r, "status_code", r)) for r in rs if not (hasattr(r, "status_code") and r.status_code < 400)]
    st.add("1 panel (7 istek)", time.perf_counter() - t0, not bad, ",".join(bad))
    t0 = time.perf_counter()
    try:
        r = await client.post("/api/v1/interview/start", headers=h, json={"role": "Backend Geliştirici", "topic": "REST API"})
        ok = r.status_code == 200
        st.add("2 mülakat başlat", time.perf_counter() - t0, ok, f"{r.status_code} {r.text[:60]}")
        if not ok:
            return
        iid = r.json()["interview_id"]
    except Exception as e:
        st.add("2 mülakat başlat", time.perf_counter() - t0, False, type(e).__name__); return
    complete = False
    for i in range(6):
        await asyncio.sleep(random.uniform(*THINK))
        t0 = time.perf_counter(); first = None; event = None; done = None
        try:
            async with client.stream("POST", "/api/v1/interview/chat/stream", headers=h,
                                     json={"interview_id": iid, "message": f"Cevap {i}: sürümlemeyi URL'de tutar, eski sürümü bir süre desteklerim."}) as r:
                if r.status_code != 200:
                    st.add("3 cevap → yeni soru (toplam)", time.perf_counter() - t0, False, f"{r.status_code}"); return
                async for line in r.aiter_lines():
                    if line.startswith("event: "):
                        event = line[7:]
                        if event == "chunk" and first is None:
                            first = time.perf_counter() - t0
                    elif line.startswith("data: ") and event in ("done", "error"):
                        done = (event, json.loads(line[6:]))
            total = time.perf_counter() - t0
            ok = bool(done) and done[0] == "done"
            st.add("3 cevap → yeni soru (toplam)", total, ok, json.dumps(done[1] if done else "akış yarım", ensure_ascii=False)[:80])
            if first is not None:
                st.add("3a cevap → ilk kelime", first, True)
            if ok and done[1].get("interview_complete"):
                complete = True; break
            if not ok:
                return
        except Exception as e:
            st.add("3 cevap → yeni soru (toplam)", time.perf_counter() - t0, False, type(e).__name__); return
    st.add("4 mülakat tamamlandı", 0, complete, "değerlendirme gelmedi")


def report(n, st: Stats, wall):
    print(f"\n=== {n} eşzamanlı aday — {wall:.0f} sn ===")
    for name in sorted(st.t):
        xs = sorted(st.t[name]); e = len(st.err[name])
        if name.startswith("4"):
            print(f"  {name:32} {len(xs)-e}/{len(xs)} tamamlandı"); continue
        p95 = xs[min(len(xs) - 1, int(len(xs) * 0.95))]
        print(f"  {name:32} n={len(xs):3}  p50={statistics.median(xs):5.2f}s  p95={p95:5.2f}s  max={xs[-1]:5.2f}s  hata={e}")
    for name, es in st.err.items():
        if es:
            print(f"    ! {name}: {sorted(set(es))[:3]}")


async def run_stage(n, tokens):
    st = Stats(); gate = asyncio.Event()
    limits = httpx.Limits(max_connections=n * 8, max_keepalive_connections=n * 8)
    async with httpx.AsyncClient(base_url=API, timeout=180, limits=limits) as client:
        tasks = [asyncio.create_task(candidate(client, tokens[i], st, gate)) for i in range(n)]
        t0 = time.perf_counter(); gate.set()
        await asyncio.gather(*tasks)
        report(n, st, time.perf_counter() - t0)


def main():
    stages = [int(x) for x in sys.argv[1:]] or [5, 10, 25, 50]
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    world = World(load_test_env())  # canlı veritabanında çalışmayı reddeder
    try:
        users = [world.user(f"L{i}") for i in range(max(stages))]
        tokens = [u["token"] for u in users]
        print(f"{len(tokens)} geçici aday hazır")
        for n in stages:
            asyncio.run(run_stage(n, tokens))
    finally:
        print("temizlik:", world.cleanup() or "tamam")


if __name__ == "__main__":
    main()
