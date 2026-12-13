import type {
  AgentResponsePayload,
  ChatMessage,
  CompoundSearchResponse,
  CompoundStructure,
  ConversationSummary,
  DocumentMetadata,
  DocumentPagePreview,
  ReportDetail,
  ResponseMode,
  SourceScope,
  UserContext,
} from "./types";

let activeDemoUser = "demo-researcher";

export function setActiveDemoUser(userId: string): void {
  activeDemoUser = userId;
}

export function getActiveDemoUser(): string {
  return activeDemoUser;
}

function authHeaders(extra?: HeadersInit): HeadersInit {
  return {
    "X-Demo-User": activeDemoUser,
    ...extra,
  };
}

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    ...init,
    headers: authHeaders(init?.headers),
  });
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const body = await resp.json();
      msg = body.detail || msg;
    } catch {
      // keep status text
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export async function fetchWorkspaceMe(): Promise<{
  user: UserContext;
  demo_accounts: UserContext[];
  limits: { max_pdf_bytes: number; max_pdf_pages: number; max_files_per_conversation: number };
}> {
  return apiJson("/api/workspace/me");
}

export async function searchCompounds(q: string): Promise<CompoundSearchResponse> {
  return apiJson(`/api/compounds/search?q=${encodeURIComponent(q)}`);
}

export async function fetchCompoundStructure(compoundId: string): Promise<CompoundStructure> {
  return apiJson(`/api/compounds/${encodeURIComponent(compoundId)}/structure`);
}

export async function fetchModulePreview(
  moduleId: string,
  q: string,
  compoundId?: string | null
): Promise<AgentResponsePayload> {
  const params = new URLSearchParams({ q });
  if (compoundId) params.set("compound_id", compoundId);
  return apiJson(`/api/modules/${encodeURIComponent(moduleId)}?${params.toString()}`);
}

export async function listDocuments(): Promise<DocumentMetadata[]> {
  return apiJson("/api/documents");
}

export function uploadPdfDocument(
  file: File,
  onProgress: (pct: number) => void
): Promise<DocumentMetadata> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/documents");
    xhr.setRequestHeader("X-Demo-User", activeDemoUser);
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable) {
        onProgress(Math.round((ev.loaded / ev.total) * 100));
      }
    };
    xhr.onload = () => {
      try {
        const data = JSON.parse(xhr.responseText);
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(data as DocumentMetadata);
        } else {
          reject(new Error(data.detail || `Upload failed (${xhr.status})`));
        }
      } catch {
        reject(new Error(`Upload failed (${xhr.status})`));
      }
    };
    xhr.onerror = () => reject(new Error("Network error while uploading PDF."));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

export async function retryDocument(documentId: string): Promise<DocumentMetadata> {
  return apiJson(`/api/documents/${encodeURIComponent(documentId)}/retry`, { method: "POST" });
}

export async function deleteDocument(documentId: string): Promise<void> {
  await apiJson(`/api/documents/${encodeURIComponent(documentId)}`, { method: "DELETE" });
}

export async function fetchDocumentPagePreview(
  documentId: string,
  pageNumber: number
): Promise<DocumentPagePreview> {
  return apiJson(
    `/api/documents/${encodeURIComponent(documentId)}/pages/${pageNumber}`
  );
}

export function getDocumentFileUrl(documentId: string): string {
  return `/api/documents/${encodeURIComponent(documentId)}/file?demo_user=${encodeURIComponent(activeDemoUser)}`;
}

export async function listConversations(): Promise<ConversationSummary[]> {
  return apiJson("/api/conversations");
}

export async function fetchConversation(conversationId: string): Promise<{
  conversation: Record<string, unknown>;
  messages: ChatMessage[];
}> {
  return apiJson(`/api/conversations/${encodeURIComponent(conversationId)}`);
}

export async function submitChat(payload: {
  conversation_id?: string | null;
  message: string;
  selected_compound_id?: string | null;
  selected_module?: string | null;
  document_ids: string[];
  source_scope: SourceScope;
  response_mode: ResponseMode;
}): Promise<{ request_id: string; conversation_id: string; stream_url: string }> {
  return apiJson("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function cancelChat(requestId: string): Promise<void> {
  await apiJson(`/api/chat/${encodeURIComponent(requestId)}/cancel`, { method: "POST" });
}

export function subscribeChatStream(
  requestId: string,
  onEvent: (eventName: string, payload: Record<string, unknown>) => void,
  onTransportError: () => void
): () => void {
  const url = `/api/chat/${encodeURIComponent(requestId)}/events?demo_user=${encodeURIComponent(activeDemoUser)}`;
  const es = new EventSource(url);
  let closedByTerminal = false;

  const eventNames = [
    "request.accepted",
    "request.classified",
    "agent.started",
    "agent.progress",
    "agent.completed",
    "agent.failed",
    "evidence.merged",
    "answer.delta",
    "answer.completed",
    "request.failed",
    "request.cancelled",
  ];

  for (const name of eventNames) {
    es.addEventListener(name, (ev: MessageEvent) => {
      try {
        const parsed = JSON.parse(ev.data) as Record<string, unknown>;
        onEvent(name, parsed);
        if (name === "answer.completed" || name === "request.failed" || name === "request.cancelled") {
          closedByTerminal = true;
          es.close();
        }
      } catch {
        // ignore malformed frame
      }
    });
  }

  es.onerror = () => {
    if (!closedByTerminal && es.readyState === EventSource.CLOSED) {
      onTransportError();
    }
  };

  return () => {
    closedByTerminal = true;
    es.close();
  };
}

export async function createReport(payload: {
  request_id: string;
  conversation_id: string;
  title?: string;
}): Promise<ReportDetail> {
  return apiJson("/api/reports", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getReportPdfUrl(reportId: string): string {
  return `/api/reports/${encodeURIComponent(reportId)}/pdf?demo_user=${encodeURIComponent(activeDemoUser)}`;
}

// ---- Research Questionnaire & Comprehensive Reports ----

export interface DefaultQuestionnaireCategory {
  category_id: string;
  title: string;
  primary_source: string;
  questions: Array<{
    question_id: string;
    question_text: string;
    category: string;
    category_title: string;
    question_type: string;
  }>;
}

export interface ExecutedQuestionRecord {
  question_id: string;
  question_text: string;
  category: string;
  category_title: string;
  question_type: "predefined" | "user_added";
  assigned_agents: string[];
  execution_status: string;
  answer: string;
  evidence: string[];
  citations: Array<{ label: string; url?: string | null; provider?: string }>;
  confidence: string;
  limitations: string;
}

export interface ResearchRunPayload {
  research_id: string;
  compound_id?: string | null;
  compound_name: string;
  status: string;
  questions: ExecutedQuestionRecord[];
  created_at: string;
}

export interface SavedReportSummary {
  report_id: string;
  research_id?: string;
  compound_name?: string;
  title: string;
  question_count?: number;
  evidence_count?: number;
  generated_at: string;
  download_url?: string;
}

export interface ProviderStatusEntry {
  provider_id: string;
  provider_name: string;
  category: string;
  endpoint: string;
  configured: boolean;
  status: string;
  last_checked?: string | null;
  last_success?: string | null;
  error_message?: string | null;
  attribution?: string | null;
}

export async function fetchDefaultQuestionnaire(): Promise<DefaultQuestionnaireCategory[]> {
  return apiJson("/api/research/questionnaire/defaults");
}

export async function createResearchQuestionnaire(payload: {
  compound_id?: string | null;
  compound_name: string;
  selected_question_ids: string[];
  custom_questions: Array<{ category: string; question_text: string }>;
  document_ids: string[];
}): Promise<ResearchRunPayload> {
  return apiJson("/api/research/questions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function runResearchQuestionnaire(researchId: string): Promise<ResearchRunPayload> {
  return apiJson(`/api/research/${encodeURIComponent(researchId)}/run`, { method: "POST" });
}

export async function generateComprehensiveReport(researchId: string): Promise<SavedReportSummary> {
  return apiJson(`/api/research/${encodeURIComponent(researchId)}/report/generate`, { method: "POST" });
}

export async function listSavedReports(): Promise<SavedReportSummary[]> {
  return apiJson("/api/reports");
}

export async function deleteSavedReport(reportId: string): Promise<void> {
  await apiJson(`/api/reports/${encodeURIComponent(reportId)}`, { method: "DELETE" });
}

export function getComprehensiveDownloadUrl(reportId: string): string {
  return `/api/reports/${encodeURIComponent(reportId)}/download?demo_user=${encodeURIComponent(activeDemoUser)}`;
}

export async function fetchProviderStatuses(): Promise<ProviderStatusEntry[]> {
  return apiJson("/api/providers/status");
}

export async function runLiveProviderTests(compound = "Metformin"): Promise<ProviderStatusEntry[]> {
  return apiJson(`/api/providers/test?compound=${encodeURIComponent(compound)}`, { method: "POST" });
}
