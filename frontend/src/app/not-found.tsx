import Link from "next/link";

export default function NotFound() {
  return <main className="grid min-h-dvh place-items-center p-6 text-center"><div><h1 className="display text-[40px]">Page not found</h1><p className="mt-3 text-soft">There is no page at this address.</p><Link href="/overview" className="mt-6 inline-block rounded-md bg-ink px-4 py-2 font-medium text-white hover:bg-ink-2">Go to the overview</Link></div></main>;
}
