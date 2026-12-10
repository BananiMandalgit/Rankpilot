import { http } from '../lib/http';

export type AEOState = 'pass' | 'fail' | 'unavailable';
export type AEOCriterionId =
	| 'aeo.heading_structure'
	| 'aeo.question_like_content'
	| 'aeo.content_depth'
	| 'aeo.faq_signal'
	| 'aeo.question_answer_structure'
	| 'aeo.structured_data'
	| 'aeo.freshness';
export type SEORuleId =
	| 'seo.title_present'
	| 'seo.meta_description_present'
	| 'seo.h1_present'
	| 'seo.images_alt'
	| 'seo.content_length';
export type CorrectableSEORuleId =
	| 'seo.title_present'
	| 'seo.meta_description_present'
	| 'seo.h1_present';
export type VerificationStatus = 'verified' | 'rejected' | 'unverifiable';
export type AIStatus =
	| 'not_configured'
	| 'generated'
	| 'failed'
	| 'invalid_response';
export type CorrectionOperation =
	| 'set_title'
	| 'set_meta_description'
	| 'insert_h1';

export interface CriterionEvidence {
	source: string;
	observed: string;
	expected?: string | null;
}

export interface AEOCriterionResult {
	criterion_id: AEOCriterionId;
	weight: number;
	state: AEOState;
	evidence: CriterionEvidence[];
	unavailable_reason?: string | null;
}

export interface SEORuleResult {
	rule_id: SEORuleId;
	passed: boolean;
	evidence: CriterionEvidence[];
}

export interface CorrectiveAction {
	target_rule_id: CorrectableSEORuleId;
	operation: CorrectionOperation;
	value: string;
}

export interface CorrectionVerification {
	target_rule_id: SEORuleId;
	status: VerificationStatus;
	corrective_action?: CorrectiveAction | null;
	before_score: number;
	simulated_after_score?: number | null;
	target_resolved?: boolean | null;
	regressions: string[];
	evidence: CriterionEvidence[];
	reason?: string | null;
}

export interface AnalyzeResponse {
	url: string;
	seo_score: number;
	aeo_score: number;
	issues: unknown[];
	recommendations: unknown[];
	aeo_criteria?: AEOCriterionResult[];
	aeo_readiness_score?: number | null;
	aeo_evidence_coverage?: number | null;
	aeo_coverage_adjusted_score?: number | null;
	seo_rule_results?: SEORuleResult[];
	correction_verifications?: CorrectionVerification[];
	ai_status?: AIStatus | null;
}

export async function analyzeWebsite(url: string): Promise<AnalyzeResponse> {
	const response = await http.post<AnalyzeResponse>('/analyze', { url });
	return response.data;
}
