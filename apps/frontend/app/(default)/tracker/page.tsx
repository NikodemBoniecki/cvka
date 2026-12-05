import { redirect } from 'next/navigation';

/** Application tracking is dormant in the MVP. */
export default function TrackerPage() {
  redirect('/dashboard');
}
