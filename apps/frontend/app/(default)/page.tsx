import LandingPage from '@/components/home/landing-page';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'CVKA — Dopasuj CV do oferty pracy',
  description:
    'Wybierz CV, dodaj ofertę pracy i sprawdź proponowane zmiany. Zacznij od trzech bezpłatnych dopasowań.',
};

export default function Home() {
  return <LandingPage />;
}
