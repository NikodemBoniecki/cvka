export const MANUAL_CREATE_SAVED_NOTICE_KEY = 'cvka.manualCreateSavedNotice';
export const RESUME_EDITED_NOTICE_KEY = 'cvka.resumeEditedNotice';

export function flagManualCreateSavedNotice(): void {
  try {
    sessionStorage.setItem(MANUAL_CREATE_SAVED_NOTICE_KEY, '1');
  } catch {
    // The CV is saved even if this browser blocks session storage.
  }
}

export function consumeManualCreateSavedNotice(): boolean {
  try {
    const shouldShow = sessionStorage.getItem(MANUAL_CREATE_SAVED_NOTICE_KEY) === '1';
    if (shouldShow) sessionStorage.removeItem(MANUAL_CREATE_SAVED_NOTICE_KEY);
    return shouldShow;
  } catch {
    return false;
  }
}

export function flagResumeEditedNotice(): void {
  try {
    sessionStorage.setItem(RESUME_EDITED_NOTICE_KEY, '1');
  } catch {
    // The CV is saved even if this browser blocks session storage.
  }
}

export function consumeResumeEditedNotice(): boolean {
  try {
    const shouldShow = sessionStorage.getItem(RESUME_EDITED_NOTICE_KEY) === '1';
    if (shouldShow) sessionStorage.removeItem(RESUME_EDITED_NOTICE_KEY);
    return shouldShow;
  } catch {
    return false;
  }
}
