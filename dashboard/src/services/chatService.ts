export type InterviewLanguage = "tr" | "en";

export interface StartInterviewRequest {
  language?: InterviewLanguage;
  role: string;
  topic: string;
  difficulty?: string;
  user_id?: string;
  cv_id?: string;
  job_id?: string;
  org_id?: string;
  assignment_id?: string;
  question_ids?: string[];
}

/** Mülakatın opsiyonel bağlamı: kişiselleştirme (CV/ilan) ve kurum (kota, kurum soru bankası, eğitmen görünürlüğü). */
export interface StartInterviewContext {
  cvId?: string;
  jobId?: string;
  orgId?: string;
  /** Ödevden başlatılırsa rol/konu/zorluk ve kurum backend'de ödevden alınır. */
  assignmentId?: string;
  /** Konuşma dili; verilmezse Türkçe. */
  language?: InterviewLanguage;
  /** Pratik setindeki sorular; mülakat bu sorularla, bu sırayla yapılır. */
  questionIds?: string[];
}

export interface StartInterviewResponse {
  interview_id: string;
  first_message: string;
}

export interface ChatRequest {
  interview_id: string;
  message: string;
}

export interface EvaluationData {
  technical_score: number;
  confidence_score: number;
  vocabulary_score: number;
  feedback: string;
}

export interface ChatResponse {
  response: string;
  interview_complete: boolean;
  evaluation?: EvaluationData;
}

export interface ChatStreamDoneData {
  interview_complete: boolean;
  evaluation: EvaluationData | null;
}

export type StarComponent = "situation" | "task" | "action" | "result";

/** Davranışsal mülakatta bir cevabın kural tabanlı STAR analizi (bkz. backend star_service). */
/** GET /api/v1/interview/me satırı (backend: schemas/interview.py InterviewSummary). */
export interface InterviewSummary {
  id: string;
  user_id: string;
  role: string;
  topic: string;
  difficulty?: string | null;
  language?: InterviewLanguage | null;
  status: string;
  technical_score: number | null;
  confidence_score: number | null;
  vocabulary_score: number | null;
  average_score: number | null;
  objective_confidence_pct?: number | null;
  created_at: string;
}

export interface InterviewMessage {
  role: string;
  content: string;
  created_at: string;
  coaching?: StarAnalysis | null;
}

/** GET /api/v1/interview/{id} */
export interface InterviewDetail extends InterviewSummary {
  feedback: string | null;
  messages: InterviewMessage[];
}

/** GET /api/v1/analytics/results/{id} (backend: schemas/analytics.py AnalyticsResponse). */
export interface InterviewAnalytics {
  interview_id: string;
  confidence_pct: number;
  eye_contact_pct: number;
  pause_count: number;
  filler_word_count: number;
  filler_words_detail: Record<string, number>;
  speech_rate_wpm: number;
  dominant_emotion: string;
  emotion_distribution: Record<string, number>;
  transcript: string;
  analysis_status: string;
  error_message: string | null;
}

export interface StarAnalysis {
  components: Record<StarComponent, boolean>;
  score: number;
  voice: "ben" | "biz" | "karisik";
  quantified_result: boolean;
  word_count: number;
  tips: string[];
}

export interface ChatStreamHandlers {
  /** Davranışsal mülakatta, adayın az önce gönderdiği cevabın STAR analizi (yeni sorudan önce gelir). */
  onStar?: (star: StarAnalysis) => void;
  /** Yeni bir metin parçası üretildiğinde çağrılır (art arda birleştirilmeli). */
  onChunk: (text: string) => void;
  /** Akış başarıyla tamamlandığında bir kez çağrılır. */
  onDone: (data: ChatStreamDoneData) => void;
  /** Akış hiç başlamadan ya da yarıda hata verirse çağrılır. */
  onError: (detail: string, partialSaved: boolean, evaluationFailed?: boolean) => void;
}

import { api } from "../lib/api";
import Cookies from "js-cookie";

export const chatService = {
  /**
   * Yeni bir mülakat oturumu başlatır.
   */
  async startInterview(role: string, topic: string, difficulty?: string, context: StartInterviewContext = {}): Promise<StartInterviewResponse> {
    try {
      const response = await api.post("/api/v1/interview/start", { role, topic, difficulty, cv_id: context.cvId, job_id: context.jobId, org_id: context.orgId, assignment_id: context.assignmentId, language: context.language, question_ids: context.questionIds } satisfies StartInterviewRequest);
      return response.data;
    } catch (error: unknown) {
      const e = error as { response?: { data?: { detail?: string } }, message?: string };
      throw new Error(
        e.response?.data?.detail ?? `API hatası: ${e.message}`
      );
    }
  },

  /**
   * Aday, MAX_INTERVIEW_QUESTIONS'a ulaşılmadan mülakatı erken bitirmek
   * istediğinde çağrılır. Mülakatın bitişi backend'de sunucu taraflı soru
   * sayacına bağlı olduğundan (bkz. /chat), LLM'e "bitir" mesajı göndermek
   * işe yaramaz — bu ayrı uç nokta soru sayısına bakmaksızın o ana kadarki
   * geçmişle nihai değerlendirmeyi zorlar.
   */
  async finishInterviewEarly(interview_id: string): Promise<ChatResponse> {
    try {
      const response = await api.post(`/api/v1/interview/${interview_id}/finish`);
      return response.data;
    } catch (error: unknown) {
      const e = error as { response?: { status?: number; data?: { detail?: string } }, message?: string };
      // 503: değerlendirme yapılamadı (mülakat 0 puanla kapatılmadı); çağıran "tekrar dene" gösterir.
      throw Object.assign(new Error(e.response?.data?.detail ?? `API hatası: ${e.message}`), {
        status: e.response?.status,
      });
    }
  },

  /**
   * Kullanıcının cevabını backend'e gönderir ve AI'ın yeni sorusunu (veya
   * mülakat bittiyse nihai değerlendirmeyi) SSE ile token-token akıtır.
   *
   * Not: axios yerine native `fetch` kullanılıyor — tarayıcıda streaming
   * response body'sini okumak için `ReadableStream` gerekiyor, axios bunu
   * (XHR tabanlı olduğu için) native destekliyor gibi görünse de progressive
   * okuma için ek karmaşıklık gerektiriyor; fetch + ReadableStream burada
   * daha basit ve güvenilir.
   */
  async sendMessageStream(
    interview_id: string,
    message: string,
    { onStar, onChunk, onDone, onError }: ChatStreamHandlers
  ): Promise<void> {
    const token = Cookies.get("token");
    const baseURL = api.defaults.baseURL ?? "";

    let resp: Response;
    try {
      resp = await fetch(`${baseURL}/api/v1/interview/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ interview_id, message } satisfies ChatRequest),
      });
    } catch (networkError: unknown) {
      const e = networkError as { message?: string };
      onError(`Bağlantı kurulamadı: ${e.message ?? "bilinmeyen hata"}`, false);
      return;
    }

    if (!resp.ok || !resp.body) {
      let detail = `API hatası: HTTP ${resp.status}`;
      try {
        const errJson: unknown = await resp.json();
        if (errJson && typeof errJson === "object" && "detail" in errJson && typeof errJson.detail === "string") {
          detail = errJson.detail;
        }
      } catch {
        // gövde JSON değilse varsayılan mesajı kullan
      }
      onError(detail, false);
      return;
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      let sepIndex: number;
      while ((sepIndex = buffer.indexOf("\n\n")) !== -1) {
        const rawEvent = buffer.slice(0, sepIndex);
        buffer = buffer.slice(sepIndex + 2);

        let eventType = "";
        let dataLine = "";
        for (const line of rawEvent.split("\n")) {
          if (line.startsWith("event:")) eventType = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLine = line.slice(5).trim();
        }
        if (!eventType || !dataLine) continue;

        let parsed: unknown;
        try {
          parsed = JSON.parse(dataLine);
        } catch {
          continue;
        }

        if (eventType === "star") {
          onStar?.(parsed as StarAnalysis);
        } else if (eventType === "chunk") {
          onChunk(parsed as string);
        } else if (eventType === "done") {
          onDone(parsed as ChatStreamDoneData);
        } else if (eventType === "error") {
          const err = parsed as { detail?: string; partial_saved?: boolean; evaluation_failed?: boolean };
          onError(err.detail ?? "Bilinmeyen bir hata oluştu.", !!err.partial_saved, !!err.evaluation_failed);
        }
      }
    }
  },

  /**
   * Kullanıcının geçmiş mülakatlarını getirir (auth token üzerinden me endpointi).
   */
  async getMyInterviews(): Promise<InterviewSummary[]> {
    try {
      const response = await api.get(`/api/v1/interview/me`);
      return response.data;
    } catch (error: unknown) {
      const e = error as { response?: { data?: { detail?: string } }, message?: string };
      throw new Error(
        e.response?.data?.detail ?? `API hatası: ${e.message}`
      );
    }
  },

  /** Yarıda kalmış kendi mülakatını siler (tamamlanmış mülakatlar silinemez). */
  async deleteInterview(id: string): Promise<void> {
    try {
      await api.delete(`/api/v1/interview/${id}`);
    } catch (error: unknown) {
      const e = error as { response?: { data?: { detail?: string } }, message?: string };
      throw new Error(e.response?.data?.detail ?? `API hatası: ${e.message}`);
    }
  },

  /**
   * Belirli bir mülakatın detaylarını getirir (skorlar, mesajlar, feedback).
   */
  async getInterviewDetail(id: string): Promise<InterviewDetail> {
    try {
      const response = await api.get(`/api/v1/interview/${id}`);
      return response.data;
    } catch (error: unknown) {
      const e = error as { response?: { data?: { detail?: string } }, message?: string };
      throw new Error(
        e.response?.data?.detail ?? `API hatası: ${e.message}`
      );
    }
  },

  /**
   * Kaydedilen mülakat videosunu backend'e yükler.
   */
  async uploadRecording(interviewId: string, file: Blob, filename: string): Promise<{ interview_id: string; status: string; queue_position?: number | null }> {
    try {
      const formData = new FormData();
      formData.append("file", file, filename);

      const token = Cookies.get("token");
      const headers: Record<string, string> = {
        "Content-Type": "multipart/form-data",
      };
      if (token) {
        headers["Authorization"] = `Bearer ${token}`;
      }

      const response = await api.post(`/api/v1/analytics/analyze/${interviewId}`, formData, {
        headers,
      });
      return response.data;
    } catch (error: unknown) {
      const e = error as { response?: { data?: { detail?: string } }, message?: string };
      throw new Error(
        e.response?.data?.detail ?? `API hatası: ${e.message}`
      );
    }
  },

  /**
   * Mülakata ait yapay zeka analiz sonuçlarını getirir.
   */
  async getInterviewAnalytics(interviewId: string): Promise<InterviewAnalytics> {
    try {
      const token = Cookies.get("token");
      const headers: Record<string, string> = {};
      if (token) {
        headers["Authorization"] = `Bearer ${token}`;
      }
      const response = await api.get(`/api/v1/analytics/results/${interviewId}`, {
        headers,
      });
      return response.data;
    } catch (error: unknown) {
      const e = error as { response?: { data?: { detail?: string } }, message?: string };
      throw new Error(
        e.response?.data?.detail ?? `API hatası: ${e.message}`
      );
    }
  },
};
