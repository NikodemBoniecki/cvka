import { apiPost } from '@/lib/api/client';

export type JobSearchOffer = {
  source_url: string;
  role: string;
  company: string;
  location: string;
  summary: string;
  already_in_cvka?: boolean;
  cvka_status?: 'saved' | 'pending' | 'processing' | 'completed' | 'failed' | 'used' | null;
};

export type JobSearchImportResult = {
  offers: JobSearchOffer[];
  total_count: number;
  partial: boolean;
  warning: string | null;
  blocked_page: number | null;
  http_status: number | null;
};

export async function importJobSearch(url: string): Promise<JobSearchImportResult> {
  const response = await apiPost('/jobs/import-search', { url });
  if (!response.ok) {
    let detail = '';
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === 'string') detail = body.detail;
    } catch {
      // The status code still gives the page enough information to show a useful error.
    }
    throw new Error(detail || `Job search import failed (${response.status})`);
  }
  return (await response.json()) as JobSearchImportResult;
}
