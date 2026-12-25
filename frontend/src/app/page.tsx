import Link from "next/link";
import { ProductDemo } from "@/components/home/product-demo";
import { Steps } from "@/components/home/steps";
import { TryIt } from "@/components/home/try-it";
import { Logo } from "@/components/logo";

const RULES = [
  ["No yes, no call", "It rings only people who ticked the box or told your team they agree."],
  ["Stop means stop", "One “don’t call me” blocks the number. It is not called again."],
  ["Never at night", "No calls before 9 am or after 9 pm. You can narrow that, not widen it."],
  ["Never twice by accident", "If a call may have gone out, a person decides what happens next."],
  ["No invented promises", "The assistant knows only the facts about your business that you approve."],
  ["Unsure means human", "Low confidence, complaints and sensitive matters go to your team."],
];
const dark = "inline-flex min-h-10 items-center rounded-md bg-ink px-4 text-[14.5px] font-medium text-white transition-colors hover:bg-ink-2";
const light = "inline-flex min-h-10 items-center rounded-md border border-line-strong bg-surface px-4 text-[14.5px] font-medium transition-colors hover:bg-hover";

export default function Home() {
  return (
    <>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-ink focus:px-3 focus:py-2 focus:text-white">Skip to content</a>
      <header className="sticky top-0 z-30 border-b border-line bg-surface">
        <div className="mx-auto flex h-14 max-w-[1280px] items-center gap-8 px-5 sm:px-10">
          <Link href="/" className="flex items-center gap-2 text-[16px] font-semibold tracking-[-0.02em]"><Logo />Pickup</Link>
          <nav aria-label="Sections" className="hidden gap-6 text-[14px] font-medium text-soft md:flex"><a href="#try" className="hover:text-fg">Try it</a><a href="#how" className="hover:text-fg">How it works</a><a href="#rules" className="hover:text-fg">Rules</a></nav>
          <Link href="/overview" className="ml-auto inline-flex min-h-8 items-center rounded-md bg-ink px-3 text-[13.5px] font-medium text-white transition-colors hover:bg-ink-2">Open Pickup</Link>
        </div>
      </header>
      <main id="main">
        <section className="border-b border-line">
          <div className="frame">
            <div className="grid gap-x-10 gap-y-7 px-5 pb-12 pt-14 sm:px-10 lg:grid-cols-[1.7fr_1fr] lg:items-end lg:pb-14 lg:pt-20">
              <h1 className="display text-[clamp(42px,5.9vw,78px)]">Never lose a lead to a slow reply</h1>
              <div>
                <p className="max-w-md text-[17px] leading-relaxed text-soft">Pickup reads each enquiry as it arrives, calls the people who agreed to a call, and hands the serious ones to your team.</p>
                <div className="mt-6 flex flex-wrap gap-2.5"><Link href="/overview" className={dark}>Open Pickup</Link><a href="#try" className={light}>Try it on a message</a></div>
              </div>
            </div>
            <div className="overflow-hidden bg-[url(/sky.webp)] bg-cover bg-center px-3 py-8 sm:px-10 sm:py-14"><ProductDemo /></div>
            <p className="px-5 py-3 text-[13px] text-mute sm:px-10">Example leads and conversations. Pick any lead to follow it from message to handover.</p>
          </div>
        </section>
        <TryIt />
        <Steps />
        <section id="rules" aria-labelledby="rules-title" className="scroll-mt-14 border-b border-line">
          <div className="frame">
            <div className="grid gap-4 px-5 pb-14 pt-20 sm:px-10 lg:grid-cols-2 lg:pt-28">
              <h2 id="rules-title" className="display text-[clamp(32px,3.8vw,48px)]">Rules the AI cannot talk its way around</h2>
              <p className="max-w-md self-end text-[16px] leading-relaxed text-soft">The AI gives an opinion. Code makes the decision, and these six rules are fixed in it.</p>
            </div>
            <ul className="grid gap-px border-t border-line bg-line sm:grid-cols-2 lg:grid-cols-3">
              {RULES.map(([title, text]) => <li key={title} className="bg-surface px-5 py-8 sm:px-10 sm:py-10"><h3 className="text-[16px] font-medium tracking-[-0.01em]">{title}</h3><p className="mt-1.5 text-[14.5px] leading-relaxed text-mute">{text}</p></li>)}
            </ul>
          </div>
        </section>
        <section className="border-b border-line">
          <div className="frame p-3 sm:p-10">
            <div className="flex min-h-[380px] flex-col items-start justify-between gap-12 rounded-[14px] bg-[url(/sky.webp)] bg-cover bg-[position:0%_100%] p-6 max-sm:bg-[length:auto_240%] sm:p-10">
              <h2 className="display max-w-2xl text-[clamp(36px,5vw,64px)]">Send yourself an enquiry and watch it work</h2>
              <Link href="/workspace" className={dark}>Send a test enquiry</Link>
            </div>
          </div>
        </section>
      </main>
      <footer className="mx-auto flex max-w-[1280px] flex-wrap items-center gap-x-8 gap-y-4 px-5 py-8 text-[13.5px] text-mute sm:px-10">
        <span className="flex items-center gap-2 font-medium text-fg"><Logo size={18} />Pickup</span>
        <nav aria-label="Footer" className="flex flex-wrap gap-x-6 gap-y-2 sm:ml-auto"><Link href="/overview" className="hover:text-fg">Overview</Link><Link href="/workspace" className="hover:text-fg">Lead workspace</Link><Link href="/integrations" className="hover:text-fg">Integrations</Link><Link href="/settings" className="hover:text-fg">Settings</Link></nav>
      </footer>
    </>
  );
}
