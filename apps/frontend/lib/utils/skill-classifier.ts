const SOFT_SKILL_PHRASES = [
  'communication skills',
  'clear communication',
  'communication with clients',
  'communication with customers',
  'communication with users',
  'customer service',
  'customer support',
  'teamwork',
  'team collaboration',
  'active listening',
  'coordination of teams',
  'coordination of departments',
  'organization skills',
  'organizing work',
  'attention to detail',
  'problem solving',
  'problem-solving',
  'employee training',
  'staff training',
  'onboarding employees',
  'responsibility for tasks',
  'accountability',
  'interpersonal skills',
  'observacion al detalle',
  'atencion al cliente',
  'trabajo en equipo',
  'resolucion de problemas',
  'coordinacion de equipos',
  'atencion al detalle',
  'service client',
  'travail en equipe',
  'resolution de problemes',
  'attention aux details',
  'coordination des equipes',
  'atendimento ao cliente',
  'trabalho em equipe',
  'resolucao de problemas',
  'atencao aos detalhes',
  'customer communication',
  'client communication',
  'obsługa klienta',
  'komunikacja z klientami',
  'komunikacja z użytkownikami',
  'komunikacja interpersonalna',
  'współpraca zespołowa',
  'współpraca z klientami',
  'koordynacja pracy zespołów',
  'koordynacja pracy działów',
  'organizacja pracy',
  'pilnowanie szczegółów',
  'dbałość o szczegóły',
  'rozwiązywanie problemów',
  'samodzielne poszukiwanie rozwiązań',
  'szkolenie pracowników',
  'wdrażanie pracowników',
  'odpowiedzialność za realizację zadań',
  'empatia',
  'liderstwo',
  'przywództwo',
  '沟通能力',
  '团队合作',
  '客户服务',
  '解决问题',
  '注重细节',
  '顧客対応',
  'チームワーク',
  'コミュニケーション能力',
  '問題解決',
] as const;

const normalize = (value: string) =>
  value
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[‐‑‒–—]/g, '-');

const NORMALIZED_SOFT_SKILL_PHRASES = SOFT_SKILL_PHRASES.map(normalize);
const EXACT_SOFT_SKILL_NAMES = new Set(
  [
    'communication',
    'collaboration',
    'leadership',
    'empathy',
    'adaptability',
    'organization',
    'responsibility',
    'customer service',
    'teamwork',
    'problem solving',
    'time management',
    'atencion al cliente',
    'trabajo en equipo',
    'adaptabilidad',
    'liderazgo',
    'communication',
    'collaboration',
    'leadership',
    'travail en equipe',
    'communication',
    'atendimento ao cliente',
    'trabalho em equipe',
    'comunicacao',
    'colaboracao',
    'lideranca',
    'empatia',
    'adaptabilidade',
    'comunicação',
    'colaboração',
    'liderança',
    'obsługa klienta',
    'komunikacja',
    'współpraca',
    'przywództwo',
    'empatia',
    'odpowiedzialność',
    'komunikacja',
    'チームワーク',
    '沟通能力',
    '团队合作',
  ].map(normalize)
);

/** Best-effort grouping for older parsed CVs that stored soft skills as technical skills. */
export function isLikelySoftSkill(value: string): boolean {
  const normalized = normalize(value.trim());
  if (!normalized) return false;
  return (
    EXACT_SOFT_SKILL_NAMES.has(normalized) ||
    NORMALIZED_SOFT_SKILL_PHRASES.some(
      (phrase) => normalized === phrase || normalized.includes(phrase)
    )
  );
}
