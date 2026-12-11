import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { MobileTemplateGallery } from '@/components/builder/mobile-template-gallery';
import { DEFAULT_TEMPLATE_SETTINGS } from '@/lib/types/template-settings';

vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t: (key: string) => key }) }));

describe('MobileTemplateGallery', () => {
  it('updates the sample page font size when a font-size option is selected', () => {
    function ControlledGallery() {
      const [settings, setSettings] = useState(DEFAULT_TEMPLATE_SETTINGS);

      return (
        <MobileTemplateGallery
          settings={settings}
          onTemplateChange={(template) => setSettings((current) => ({ ...current, template }))}
          onChange={setSettings}
        />
      );
    }

    render(<ControlledGallery />);

    const page = document.querySelector('[data-mobile-resume-page]');
    expect(page).toHaveStyle({ '--mock-base-scale': '1' });

    fireEvent.click(screen.getByRole('button', { name: 'builder.mobileManual.fontSizes.large' }));

    expect(page).toHaveStyle({ '--mock-base-scale': String(14.667 / 13.333) });
  });
});
