import { ResumePreviewProvider } from '@/components/common/resume_previewer_context';
import { StatusCacheProvider } from '@/lib/context/status-cache';
import { LanguageProvider } from '@/lib/context/language-context';
import { LocalizedErrorBoundary } from '@/components/common/error-boundary';
import { MotionProvider } from '@/components/common/motion-provider';
import { LazyToaster } from '@/components/ui/lazy-toaster';
import { AppNavigation } from '@/components/common/app-navigation';

export default function DefaultLayout({ children }: { children: React.ReactNode }) {
  return (
    <StatusCacheProvider>
      <LanguageProvider>
        <ResumePreviewProvider>
          <LocalizedErrorBoundary>
            <MotionProvider>
              <main className="flex min-h-screen flex-col">
                <AppNavigation />
                <div className="flex-1 pb-[calc(4.25rem+env(safe-area-inset-bottom))] md:pb-0">
                  {children}
                </div>
              </main>
            </MotionProvider>
          </LocalizedErrorBoundary>
        </ResumePreviewProvider>
        <LazyToaster />
      </LanguageProvider>
    </StatusCacheProvider>
  );
}
