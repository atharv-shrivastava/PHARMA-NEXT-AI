import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  cancelChat,
  createReport,
  deleteDocument,
  fetchCompoundStructure,
  fetchConversation,
  fetchModulePreview,
  fetchWorkspaceMe,
  listConversations,
  listDocuments,
  retryDocument,
  setActiveDemoUser,
  submitChat,
  subscribeChatStream,
  uploadPdfDocument,
} from "./api";
import { ChatWorkspace, PendingUpload } from "./components/ChatWorkspace";
import { ContextPanel } from "./components/ContextPanel";
import { MolecularNavBar } from "./components/MolecularNavBar";
import { MolecularNavStage } from "./components/MolecularNavStage";
import { PdfViewerModal } from "./components/PdfViewerModal";
import { ProviderStatusPanel } from "./components/ProviderStatusPanel";
import { QuestionnairePanel } from "./components/QuestionnairePanel";
import { ReportModal } from "./components/ReportModal";
import { WorkspaceTab } from "./components/TopBar";
import { useTheme } from "./theme";
import {
  AgentResponsePayload,
  AgentRunSummary,
  AnimationLifecycleState,
  ChatMessage,
  CompoundStructure,
  CompoundSummary,
  ConversationSummary,
  DocumentMetadata,
  ModuleId,
  ReportDetail,
  ResponseMode,
  SourceScope,
  TerminalOutcome,
  UserContext,
} from "./types";

export const App: React.FC = () => {
  const { setTheme } = useTheme();
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("workspace");
  const [currentUser, setCurrentUser] = useState<UserContext | null>(null);
  const [demoAccounts, setDemoAccounts] = useState<UserContext[]>([]);

  // Navigation & Compound State
  const [selectedModule, setSelectedModule] = useState<ModuleId>("clinical_trials");
  const [selectedCompound, setSelectedCompound] = useState<CompoundSummary | null>(null);
  const [compoundStructure, setCompoundStructure] = useState<CompoundStructure | null>(null);
  const [moduleData, setModuleData] = useState<AgentResponsePayload | null>(null);
  const [moduleLoading, setModuleLoading] = useState(false);

  // Motion & Accessibility
  const [pauseMotion, setPauseMotion] = useState(false);
  const [force2D, setForce2D] = useState(false);

  // Animation Lifecycle driven by backend SSE events
  const [lifecycleState, setLifecycleState] = useState<AnimationLifecycleState>("IDLE");
  const [activeModules, setActiveModules] = useState<string[]>([]);
  const [terminalOutcome, setTerminalOutcome] = useState<TerminalOutcome>("success");
  const [burstTriggerId, setBurstTriggerId] = useState(0);

  // Chat, Documents, Conversations, Modals
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [streamingText, setStreamingText] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [activeRequestId, setActiveRequestId] = useState<string | null>(null);
  const [activeRuns, setActiveRuns] = useState<AgentRunSummary[]>([]);

  const [documents, setDocuments] = useState<DocumentMetadata[]>([]);
  const [attachedDocIds, setAttachedDocIds] = useState<string[]>([]);
  const [pendingUploads, setPendingUploads] = useState<PendingUpload[]>([]);
  const [sourceScope, setSourceScope] = useState<SourceScope>("all_sources");
  const [responseMode, setResponseMode] = useState<ResponseMode>("concise");

  const [pdfModal, setPdfModal] = useState<{ docId: string; page: number } | null>(null);
  const [reportModal, setReportModal] = useState<ReportDetail | null>(null);
  const [bannerError, setBannerError] = useState<string | null>(null);

  const unsubscribeRef = useRef<(() => void) | null>(null);
  const resetTimerRef = useRef<number | null>(null);

  const loadWorkspaceData = useCallback(async () => {
    try {
      const me = await fetchWorkspaceMe();
      setCurrentUser(me.user);
      setDemoAccounts(me.demo_accounts);
      const [docs, convs] = await Promise.all([
        listDocuments(),
        listConversations(),
      ]);
      setDocuments(docs);
      setConversations(convs);
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Failed to connect to PharmaNex API.");
    }
  }, []);

  useEffect(() => {
    void loadWorkspaceData();
    return () => {
      unsubscribeRef.current?.();
      if (resetTimerRef.current) window.clearTimeout(resetTimerRef.current);
    };
  }, [loadWorkspaceData]);

  // Fetch separate canonical 3D structure when compound changes; preserve previous valid structure on error (Section 7)
  useEffect(() => {
    if (!selectedCompound) {
      setCompoundStructure(null);
      return;
    }
    let active = true;
    fetchCompoundStructure(selectedCompound.compound_id)
      .then((s) => {
        if (active) setCompoundStructure(s);
      })
      .catch((err: Error) => {
        if (active) {
          setBannerError(`Could not load structure for ${selectedCompound.canonical_name}: ${err.message}`);
        }
      });
    return () => {
      active = false;
    };
  }, [selectedCompound]);

  // Fetch module preview when selectedModule or selectedCompound changes (only for user-searched compound)
  const refreshModule = useCallback(async () => {
    if (selectedModule === "internal_knowledge") return;
    if (!selectedCompound) {
      setModuleData(null);
      return;
    }
    setModuleLoading(true);
    try {
      const q = selectedCompound.canonical_name;
      const data = await fetchModulePreview(selectedModule, q, selectedCompound.compound_id);
      setModuleData(data);
    } catch (err) {
      setModuleData(null);
      setBannerError(err instanceof Error ? err.message : "Module fetch failed.");
    } finally {
      setModuleLoading(false);
    }
  }, [selectedModule, selectedCompound]);

  useEffect(() => {
    void refreshModule();
  }, [refreshModule]);

  const triggerTerminalBurst = useCallback((outcome: TerminalOutcome) => {
    if (resetTimerRef.current) window.clearTimeout(resetTimerRef.current);
    setTerminalOutcome(outcome);
    setLifecycleState("BURST_RESET");
    setBurstTriggerId((n) => n + 1);
    resetTimerRef.current = window.setTimeout(() => {
      setLifecycleState("IDLE");
      setActiveModules([]);
    }, 520);
  }, []);

  const handleSwitchUser = async (userId: string) => {
    unsubscribeRef.current?.();
    setActiveDemoUser(userId);
    setConversationId(null);
    setMessages([]);
    setAttachedDocIds([]);
    setStreamingText("");
    setIsStreaming(false);
    setLifecycleState("IDLE");
    await loadWorkspaceData();
  };

  const handleNewConversation = () => {
    unsubscribeRef.current?.();
    setConversationId(null);
    setMessages([]);
    setStreamingText("");
    setIsStreaming(false);
    setActiveRequestId(null);
    setActiveRuns([]);
    setLifecycleState("IDLE");
  };

  const handleSelectConversation = async (convId: string) => {
    try {
      const data = await fetchConversation(convId);
      setConversationId(convId);
      setMessages(data.messages);
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Could not load conversation.");
    }
  };

  const handleUploadFiles = async (files: FileList) => {
    for (const file of Array.from(files)) {
      const tempId = `tmp-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setPendingUploads((prev) => [
        ...prev,
        {
          tempId,
          filename: file.name,
          sizeBytes: file.size,
          progress: 0,
          status: "uploading",
        },
      ]);
      try {
        const doc = await uploadPdfDocument(file, (pct) => {
          setPendingUploads((prev) =>
            prev.map((p) => (p.tempId === tempId ? { ...p, progress: pct } : p))
          );
        });
        setPendingUploads((prev) => prev.filter((p) => p.tempId !== tempId));
        setDocuments((prev) => [doc, ...prev]);
        if (doc.ingestion_status === "indexed") {
          setAttachedDocIds((prev) => (prev.includes(doc.document_id) ? prev : [...prev, doc.document_id]));
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Upload failed.";
        setPendingUploads((prev) =>
          prev.map((p) => (p.tempId === tempId ? { ...p, status: "failed", error: msg } : p))
        );
      }
    }
  };

  const handleDeleteDoc = async (docId: string) => {
    try {
      await deleteDocument(docId);
      setDocuments((prev) => prev.filter((d) => d.document_id !== docId));
      setAttachedDocIds((prev) => prev.filter((id) => id !== docId));
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Failed to delete document.");
    }
  };

  const handleRetryDoc = async (docId: string) => {
    try {
      const updated = await retryDocument(docId);
      setDocuments((prev) => prev.map((d) => (d.document_id === docId ? updated : d)));
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Retry failed.");
    }
  };

  const handleSubmitQuestion = async (question: string) => {
    // Deterministically supersede prior active request if any (PRD 5.4, 15.2)
    if (isStreaming && activeRequestId) {
      unsubscribeRef.current?.();
      void cancelChat(activeRequestId).catch(() => {});
    }
    if (resetTimerRef.current) window.clearTimeout(resetTimerRef.current);

    setBannerError(null);
    setStreamingText("");
    setActiveRuns([]);
    setLifecycleState("SUBMITTED");
    setIsStreaming(true);

    const optimisticUserMsg: ChatMessage = {
      message_id: `local-${Date.now()}`,
      conversation_id: conversationId || "pending",
      role: "user",
      content: question,
      attachments: attachedDocIds,
      created_at: new Date().toISOString(),
      completion_status: "completed",
      metadata: {},
    };
    setMessages((prev) => [...prev, optimisticUserMsg]);

    try {
      const accepted = await submitChat({
        conversation_id: conversationId,
        message: question,
        selected_compound_id: selectedCompound?.compound_id || null,
        selected_module: selectedModule,
        document_ids: attachedDocIds,
        source_scope: sourceScope,
        response_mode: responseMode,
      });

      setConversationId(accepted.conversation_id);
      setActiveRequestId(accepted.request_id);

      let accumulated = "";
      unsubscribeRef.current = subscribeChatStream(
        accepted.request_id,
        (eventName, payload) => {
          if (eventName === "request.classified") {
            const mods = (payload.selected_modules as string[]) || [];
            setActiveModules(mods);
            setLifecycleState(mods.length > 0 ? "RETRIEVING" : "STREAMING");

            // Automatically switch central 3D molecule when MasterAgent resolves a compound in chat
            const resolvedId = payload.compound_id as string | null | undefined;
            const resolvedName = payload.compound_name as string | null | undefined;
            if (resolvedId && resolvedId !== selectedCompound?.compound_id) {
              setSelectedCompound({
                compound_id: resolvedId,
                canonical_name: resolvedName || resolvedId,
                synonyms: [],
                registry_identifiers: {},
                structure_source: "Resolved in Chat",
                conformer_available: true,
                resolution_status: "chat_resolved",
              });
            }
          } else if (eventName === "agent.started") {
            const mod = payload.module_id as string;
            const name = payload.agent_name as string;
            setActiveRuns((prev) => {
              const without = prev.filter((r) => r.module_id !== mod);
              return [...without, { module_id: mod, agent_name: name, status: "running", duration_ms: 0, count: 0 }];
            });
          } else if (eventName === "agent.completed" || eventName === "agent.failed") {
            const mod = payload.module_id as string;
            setActiveRuns((prev) =>
              prev.map((r) =>
                r.module_id === mod
                  ? {
                      ...r,
                      status: String(payload.status || "completed"),
                      duration_ms: Number(payload.duration_ms || 0),
                      count: Number(payload.record_count || 0),
                      error: payload.error ? String(payload.error) : null,
                    }
                  : r
              )
            );
          } else if (eventName === "evidence.merged") {
            setLifecycleState("PROCESSING");
          } else if (eventName === "answer.delta") {
            setLifecycleState("STREAMING");
            accumulated += String(payload.delta || "");
            setStreamingText(accumulated);
          } else if (eventName === "answer.completed") {
            setIsStreaming(false);
            setActiveRequestId(null);
            triggerTerminalBurst("success");
            const completedMeta = (payload.metadata as ChatMessage["metadata"]) || {};
            if (completedMeta.ui_action) {
              const act = completedMeta.ui_action;
              if (act.type === "theme" && (act.theme === "light" || act.theme === "dark")) {
                setTheme(act.theme);
              } else if (act.type === "navigate") {
                if (act.tab === "workspace" || act.tab === "questionnaire" || act.tab === "providers") {
                  setActiveTab(act.tab);
                }
                if (act.module) {
                  setSelectedModule(act.module as ModuleId);
                }
              }
            }
            const assistantMsg: ChatMessage = {
              message_id: String(payload.message_id || `ast-${Date.now()}`),
              conversation_id: String(payload.conversation_id || accepted.conversation_id),
              role: "assistant",
              content: accumulated,
              attachments: attachedDocIds,
              request_id: accepted.request_id,
              created_at: new Date().toISOString(),
              completion_status: "completed",
              metadata: completedMeta,
            };
            setMessages((prev) => [...prev, assistantMsg]);
            setStreamingText("");
            void listConversations().then(setConversations).catch(() => {});
          } else if (eventName === "request.cancelled") {
            setIsStreaming(false);
            setActiveRequestId(null);
            triggerTerminalBurst("cancelled");
            setMessages((prev) => [
              ...prev,
              {
                message_id: `can-${Date.now()}`,
                conversation_id: accepted.conversation_id,
                role: "assistant",
                content: "Request cancelled by user before completion.",
                attachments: [],
                request_id: accepted.request_id,
                created_at: new Date().toISOString(),
                completion_status: "cancelled",
                metadata: { cancelled: true },
              },
            ]);
            setStreamingText("");
          } else if (eventName === "request.failed") {
            setIsStreaming(false);
            setActiveRequestId(null);
            triggerTerminalBurst("error");
            setMessages((prev) => [
              ...prev,
              {
                message_id: `err-${Date.now()}`,
                conversation_id: accepted.conversation_id,
                role: "assistant",
                content: `Research request failed: ${String(payload.error || "Unknown error")}`,
                attachments: [],
                request_id: accepted.request_id,
                created_at: new Date().toISOString(),
                completion_status: "failed",
                metadata: { error: String(payload.error || "") },
              },
            ]);
            setStreamingText("");
          }
        },
        () => {
          // Transport reconnect/recovery fallback
          setIsStreaming(false);
          triggerTerminalBurst("error");
          if (accepted.conversation_id) {
            void handleSelectConversation(accepted.conversation_id);
          }
        }
      );
    } catch (err) {
      setIsStreaming(false);
      triggerTerminalBurst("error");
      setBannerError(err instanceof Error ? err.message : "Failed to submit chat request.");
    }
  };

  const handleCancelStream = async () => {
    if (!activeRequestId) return;
    try {
      await cancelChat(activeRequestId);
    } catch {
      setIsStreaming(false);
      triggerTerminalBurst("cancelled");
    }
  };

  const handleGenerateReport = async (reqId: string, convId: string) => {
    try {
      const rep = await createReport({ request_id: reqId, conversation_id: convId });
      setReportModal(rep);
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : "Report generation failed.");
    }
  };

  const attachedDocs = documents.filter((d) => attachedDocIds.includes(d.document_id));

  return (
    <div className="app-shell">
      <MolecularNavBar
        activeTab={activeTab}
        selectedModule={selectedModule}
        onNavigate={(tab, mod) => {
          setActiveTab(tab);
          if (mod) setSelectedModule(mod);
        }}
        selectedCompound={selectedCompound}
        onSelectCompound={setSelectedCompound}
        currentUser={currentUser}
        demoAccounts={demoAccounts}
        onSwitchUser={(uid) => void handleSwitchUser(uid)}
        onNewConversation={handleNewConversation}
      />

      {bannerError && (
        <div
          role="alert"
          style={{
            margin: "10px 20px 0",
            padding: "8px 12px",
            borderRadius: 10,
            background: "rgba(244, 63, 94, 0.16)",
            border: "1px solid rgba(244, 63, 94, 0.45)",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            fontSize: "0.84rem",
          }}
        >
          <span>{bannerError}</span>
          <button
            type="button"
            className="pill-btn"
            style={{ padding: "2px 8px" }}
            onClick={() => setBannerError(null)}
          >
            Dismiss
          </button>
        </div>
      )}

      {activeTab === "questionnaire" ? (
        <QuestionnairePanel
          selectedCompound={selectedCompound}
          attachedDocIds={attachedDocIds}
          onStartResearchLifecycle={() => setLifecycleState("RETRIEVING")}
          onFinishResearchLifecycle={(ok) => triggerTerminalBurst(ok ? "success" : "error")}
        />
      ) : activeTab === "providers" ? (
        <ProviderStatusPanel defaultCompound={selectedCompound?.canonical_name || ""} />
      ) : (
      <main className="workspace-main">
        <div className="left-column">
          <MolecularNavStage
            selectedModule={selectedModule}
            onSelectModule={setSelectedModule}
            selectedCompound={selectedCompound}
            compoundStructure={compoundStructure}
            lifecycleState={lifecycleState}
            activeModules={activeModules}
            agentRuns={activeRuns}
            terminalOutcome={terminalOutcome}
            burstTriggerId={burstTriggerId}
            pauseMotion={pauseMotion}
            onTogglePauseMotion={() => setPauseMotion((p) => !p)}
            force2D={force2D}
            onToggle2D={() => setForce2D((v) => !v)}
          />

          <ChatWorkspace
            messages={messages}
            streamingText={streamingText}
            isStreaming={isStreaming}
            activeRuns={activeRuns}
            attachedDocs={attachedDocs}
            pendingUploads={pendingUploads}
            sourceScope={sourceScope}
            responseMode={responseMode}
            onChangeSourceScope={setSourceScope}
            onChangeResponseMode={setResponseMode}
            onUploadFiles={(files) => void handleUploadFiles(files)}
            onRemoveAttachedDoc={(id) =>
              setAttachedDocIds((prev) => prev.filter((x) => x !== id))
            }
            onRetryDoc={(id) => void handleRetryDoc(id)}
            onDismissPending={(tid) =>
              setPendingUploads((prev) => prev.filter((p) => p.tempId !== tid))
            }
            onSubmitQuestion={handleSubmitQuestion}
            onCancelStream={() => void handleCancelStream()}
            onOpenPdfCitation={(docId, page) => setPdfModal({ docId, page })}
            onOpenModule={setSelectedModule}
            onGenerateReport={(reqId, convId) => void handleGenerateReport(reqId, convId)}
          />
        </div>

        <ContextPanel
          selectedModule={selectedModule}
          onSelectModule={setSelectedModule}
          moduleData={moduleData}
          moduleLoading={moduleLoading}
          onRefreshModule={() => void refreshModule()}
          compoundStructure={compoundStructure}
          documents={documents}
          attachedDocIds={attachedDocIds}
          onToggleAttachDoc={(id) =>
            setAttachedDocIds((prev) =>
              prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
            )
          }
          onUploadFiles={(files) => void handleUploadFiles(files)}
          onDeleteDoc={(id) => void handleDeleteDoc(id)}
          onRetryDoc={(id) => void handleRetryDoc(id)}
          onOpenPdfPage={(docId, page) => setPdfModal({ docId, page })}
          conversations={conversations}
          onSelectConversation={(cid) => void handleSelectConversation(cid)}
        />
      </main>
      )}

      {pdfModal && (
        <PdfViewerModal
          documentId={pdfModal.docId}
          initialPage={pdfModal.page}
          onClose={() => setPdfModal(null)}
        />
      )}

      {reportModal && (
        <ReportModal report={reportModal} onClose={() => setReportModal(null)} />
      )}
    </div>
  );
};

export default App;
