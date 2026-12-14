import React from 'react';
import {
  AtSign,
  Github,
  Globe,
  Linkedin,
  Mail,
  MapPin,
  Phone,
  type LucideIcon,
} from 'lucide-react';
import type { PersonalInfo } from '@/components/dashboard/resume-component';
import baseStyles from './styles/_base.module.css';
import styles from './styles/contact-details.module.css';

interface ResumeContactDetailsProps {
  personalInfo?: PersonalInfo;
  showIcons?: boolean;
}

interface ContactItem {
  label: string;
  value: string;
  href?: string;
  icon?: LucideIcon;
  showLabel?: boolean;
}

const PROFILE_FIELDS: Array<[keyof PersonalInfo, string, LucideIcon?]> = [
  ['website', 'Website', Globe],
  ['linkedin', 'LinkedIn', Linkedin],
  ['github', 'GitHub', Github],
  ['gitlab', 'GitLab', AtSign],
  ['behance', 'Behance'],
  ['dribbble', 'Dribbble'],
  ['instagram', 'Instagram'],
  ['tiktok', 'TikTok'],
  ['youtube', 'YouTube'],
  ['x', 'X'],
  ['orcid', 'ORCID'],
  ['googleScholar', 'Google Scholar'],
  ['researchGate', 'ResearchGate'],
  ['whatsapp', 'WhatsApp'],
  ['telegram', 'Telegram'],
];

const URL_PROFILE_LABELS = new Set(
  PROFILE_FIELDS.map(([, label]) => label).filter(
    (label) => !['WhatsApp', 'Telegram'].includes(label)
  )
);

function normalizedUrl(value: string): string {
  return value.replace(/^(https?:\/\/|\/\/)/i, '').replace(/^www\./i, '');
}

function contactHref(label: string, value: string): string | undefined {
  if (label === 'Email') return `mailto:${value.replace(/^mailto:/i, '')}`;
  if (label === 'Phone') return `tel:${value.replace(/^tel:/i, '')}`;
  if (/^(https?:\/\/|\/\/)/i.test(value)) return value.startsWith('//') ? `https:${value}` : value;

  const looksLikeUrl = /^(www\.)?[\w.-]+\.[a-z]{2,}(\/|$)/i.test(value);
  if (URL_PROFILE_LABELS.has(label) || looksLikeUrl) return `https://${value}`;
  return undefined;
}

function displayValue(label: string, value: string): string {
  return contactHref(label, value) && label !== 'Email' && label !== 'Phone'
    ? normalizedUrl(value)
    : value;
}

function buildItems(personalInfo: PersonalInfo): ContactItem[] {
  const items: ContactItem[] = [];
  const add = (label: string, value: string | undefined, icon?: LucideIcon, showLabel = false) => {
    const trimmed = value?.trim();
    if (!trimmed) return;
    items.push({ label, value: trimmed, href: contactHref(label, trimmed), icon, showLabel });
  };

  add('Email', personalInfo.email, Mail);
  add('Phone', personalInfo.phone, Phone);
  add('Location', personalInfo.location, MapPin);

  for (const [field, label, icon] of PROFILE_FIELDS) {
    add(label, personalInfo[field] as string | undefined, icon, !icon);
  }

  if (personalInfo.dateOfBirth) add('Data urodzenia', personalInfo.dateOfBirth, undefined, true);
  for (const field of personalInfo.customFields ?? []) {
    add(field.label || 'Profile', field.value, undefined, true);
  }

  return items;
}

export const ResumeContactDetails: React.FC<ResumeContactDetailsProps> = ({
  personalInfo,
  showIcons = false,
}) => {
  if (!personalInfo) return null;
  const items = buildItems(personalInfo);
  if (items.length === 0) return null;

  return (
    <div
      className={`${baseStyles['resume-meta']} ${styles.contactDetails}`}
      data-resume-contact-details
    >
      {items.map(({ label, value, href, icon: Icon, showLabel }) => (
        <span key={`${label}-${value}`} className={styles.contactItem} title={value}>
          {showIcons && Icon && <Icon aria-hidden="true" className={styles.contactIcon} />}
          {showLabel && <span className={styles.contactLabel}>{label}:</span>}
          {href ? (
            <a
              href={href}
              target={label === 'Email' || label === 'Phone' ? undefined : '_blank'}
              rel={label === 'Email' || label === 'Phone' ? undefined : 'noopener noreferrer'}
              className={`${baseStyles['resume-link']} ${styles.contactValue}`}
            >
              {displayValue(label, value)}
            </a>
          ) : (
            <span className={styles.contactValue}>{value}</span>
          )}
        </span>
      ))}
    </div>
  );
};
