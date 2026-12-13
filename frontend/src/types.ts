export type ModuleId =
  | "clinical_trials"
  | "research"
  | "patents"
  | "market"
  | "supply_chain"
  | "internal_knowledge";

export type DataTrustLevel =
  | "live"
  | "uploaded"
  | "cached"
  | "mock"
  | "sample"
  | "derived"
  | "unavailable";

export type SourceScope = "uploaded_documents" | "pharmanex_research" | "all_sources";
export type ResponseMode = "concise" | "expanded";

export type AnimationLifecycleState =
  | "IDLE"
  | "SUBMITTED"
  | "RETRIEVING"
  | "PROCESSING"
  | "STREAMING"
  | "BURST_RESET";

export type TerminalOutcome = "success" | "error" | "cancelled";

export interface NavNodeSpec {
  id: ModuleId;
  label: string;
  moduleTitle: string;
  shortDescription: string;
  isMockDefault: boolean;
  color: string;
  position: [number, number, number];
}

export const NAV_NODES: NavNodeSpec[] = [
  {
    id: "clinical_trials",
    label: "Clinical Trials",
    moduleTitle: "Clinical Trials Registry",
    shortDescription: "Live ClinicalTrials.gov v2 registry records, phase & endpoints",
    isMockDefault: false,
    color: "#14b8a6",
    position: [0, 2.75, 0.2],
  },
  {
    id: "research",
    label: "Research",
    moduleTitle: "PubMed / Literature",
    shortDescription: "Live NCBI PubMed publications, PMIDs, authors & study types",
    isMockDefault: false,
    color: "#38bdf8",
    position: [2.42, 1.38, -0.25],
  },
  {
    id: "patents",
    label: "Patents",
    moduleTitle: "Patent Intelligence",
    shortDescription: "Live Europe PMC patent families, applicants & publication dates",
    isMockDefault: false,
    color: "#f59e0b",
    position: [2.42, -1.38, 0.25],
  },
  {
    id: "market",
    label: "Market",
    moduleTitle: "Market & Approved Products",
    shortDescription: "Live OpenFDA Drugs@FDA approvals, sponsors & marketing status",
    isMockDefault: false,
    color: "#fb923c",
    position: [0, -2.75, -0.2],
  },
  {
    id: "supply_chain",
    label: "Supply Chain",
    moduleTitle: "Supply & Manufacturer Directory",
    shortDescription: "Live OpenFDA NDC labelers, packaging & dosage routes",
    isMockDefault: false,
    color: "#a78bfa",
    position: [-2.42, -1.38, 0.25],
  },
  {
    id: "internal_knowledge",
    label: "Internal Knowledge",
    moduleTitle: "Documents & Uploaded PDFs",
    shortDescription: "Workspace PDFs, OCR passages & page-level citations",
    isMockDefault: false,
    color: "#34d399",
    position: [-2.42, 1.38, -0.25],
  },
];

export interface UserContext {
  user_id: string;
  workspace_id: string;
  display_name: string;
  role: string;
}

export interface CompoundSummary {
  compound_id: string;
  canonical_name: string;
  synonyms: string[];
  registry_identifiers: Record<string, string>;
  formula?: string | null;
  molecular_weight?: number | null;
  therapeutic_class?: string | null;
  structure_source: string;
  conformer_available: boolean;
  resolution_status: string;
  ambiguity_note?: string | null;
}

export interface CompoundSearchResponse {
  query: string;
  ambiguous: boolean;
  ambiguity_note?: string | null;
  results: CompoundSummary[];
}

export interface AtomRecord {
  id: number;
  element: string;
  x: number;
  y: number;
  z: number;
  charge?: number;
}

export interface BondRecord {
  id: number;
  from_atom: number;
  to_atom: number;
  order: number;
  stereo?: string | null;
}

export interface CompoundStructure {
  compound_id: string;
  canonical_name: string;
  formula: string;
  molecular_weight?: number | null;
  smiles?: string | null;
  inchi_key?: string | null;
  pubchem_cid?: number | null;
  structure_source: string;
  conformer_available: boolean;
  availability_status: string;
  stereochemistry_note?: string | null;
  atoms: AtomRecord[];
  bonds: BondRecord[];
}

export interface DocumentLocation {
  document_id: string;
  filename: string;
  page_number?: number | null;
  page_range?: string | null;
  section?: string | null;
  chunk_id?: string | null;
  extraction_method?: string | null;
  ocr_status?: string | null;
}

export interface EvidenceEnvelope {
  evidence_id: string;
  agent_name: string;
  module_id: ModuleId | string;
  source_type: string;
  source_name: string;
  provider: string;
  source_url?: string | null;
  source_id?: string | null;
  retrieved_at: string;
  published_at?: string | null;
  claim: string;
  excerpt: string;
  document_location?: DocumentLocation | null;
  data_status: DataTrustLevel;
  limitations: string;
  confidence: number;
  metadata: Record<string, unknown>;
}

export interface ConflictRecord {
  topic: string;
  description: string;
  sources: string[];
  possible_reasons: string[];
}

export interface AgentRunSummary {
  agent_name: string;
  module_id: string;
  status: string;
  duration_ms: number;
  count: number;
  error?: string | null;
}

export interface DocumentMetadata {
  document_id: string;
  workspace_id: string;
  owner_id: string;
  filename: string;
  checksum: string;
  size_bytes: number;
  page_count: number;
  mime_type: string;
  ingestion_status: "queued" | "processing" | "indexed" | "failed" | "deleted";
  ocr_status: string;
  ocr_pages: number;
  native_pages: number;
  chunk_count: number;
  error_message?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentPagePreview {
  document_id: string;
  filename: string;
  page_number: number;
  page_count: number;
  extraction_method: string;
  ocr_status: string;
  text: string;
}

export interface ChatMessage {
  message_id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  attachments: string[];
  request_id?: string | null;
  created_at: string;
  completion_status: string;
  metadata: {
    summary?: string;
    compound_id?: string | null;
    compound_name?: string | null;
    ambiguity_note?: string | null;
    selected_modules?: string[];
    skipped_modules?: string[];
    agent_runs?: AgentRunSummary[];
    evidence?: EvidenceEnvelope[];
    conflicts?: ConflictRecord[];
    gaps?: string[];
    mock_warnings?: string[];
    stats?: Record<string, number>;
    cancelled?: boolean;
    error?: string;
    ui_action?: {
      type: string;
      tab?: string;
      module?: string;
      theme?: "light" | "dark";
      label?: string;
    };
    generated_report?: {
      report_id: string;
      research_id?: string;
      compound_id?: string;
      compound_name?: string;
      title: string;
      question_count?: number;
      evidence_count?: number;
      generated_at?: string;
      version?: number;
      download_url?: string;
    };
  };
}

export interface ConversationSummary {
  conversation_id: string;
  title: string;
  selected_compound_id?: string | null;
  selected_compound_name?: string | null;
  status: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ReportDetail {
  report_id: string;
  conversation_id: string;
  request_id: string;
  title: string;
  question: string;
  compound_context: Record<string, unknown>;
  executive_summary: string;
  scope_and_sources: Array<{
    agent_name: string;
    module_id: string;
    status: string;
    duration_ms: number;
    source_count: number;
    error?: string | null;
  }>;
  findings_by_domain: Record<string, Array<Record<string, unknown>>>;
  evidence_table: Array<{
    evidence_id: string;
    source_name: string;
    provider: string;
    citation: string;
    source_url?: string | null;
    data_status: string;
    published_at: string;
    retrieved_at: string;
    claim: string;
    excerpt: string;
    limitations: string;
    document_location?: DocumentLocation | null;
  }>;
  conflicts: ConflictRecord[];
  limitations_and_gaps: string[];
  mock_warnings: string[];
  version: string;
  generated_at: string;
  pdf_url: string;
}

export interface AgentResponsePayload {
  agent_name: string;
  module_id: string;
  status: string;
  query: string;
  executed_at: string;
  duration_ms: number;
  source_records: Array<Record<string, unknown>>;
  evidence_snippets: EvidenceEnvelope[];
  provenance: Record<string, unknown>;
  limitations: string[];
  warnings: string[];
  error_details?: string | null;
}
