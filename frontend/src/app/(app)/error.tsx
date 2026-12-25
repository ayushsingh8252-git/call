"use client";

import { Button } from "@/components/ui";

export default function PageError({ reset }: { reset: () => void }) {
  return <div role="alert" className="grid min-h-[60vh] place-items-center text-center"><div><h1 className="heading text-[16px]">This page stopped working</h1><p className="mb-4 mt-1 text-mute">Your data is safe. Reload the page to continue.</p><Button onClick={reset}>Reload</Button></div></div>;
}
