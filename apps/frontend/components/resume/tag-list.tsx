import React from 'react';
import baseStyles from './styles/_base.module.css';

/**
 * Skill names as plain inline text, joined by visible commas.
 *
 * The separator keeps copy/paste, screen readers and the PDF text layer (what
 * an ATS parses) reading "Python, Java, Go" instead of "PythonJavaGo".
 */
export const TagList: React.FC<{ items: string[] }> = ({ items }) => (
  <span className={baseStyles['resume-tag-list']}>
    {items.map((item, index) => (
      <React.Fragment key={index}>
        {index > 0 && <span className={baseStyles['resume-tag-separator']}>, </span>}
        <span className={baseStyles['resume-skill-pill']}>{item}</span>
      </React.Fragment>
    ))}
  </span>
);
