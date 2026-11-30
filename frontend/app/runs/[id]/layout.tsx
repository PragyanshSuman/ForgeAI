"use client";

import { useParams } from "next/navigation";
import RunShell from "@/components/RunNav";

export default function RunLayout({ children }: { children: React.ReactNode }) {
  const { id } = useParams<{ id: string }>();
  return (
    <div className="mx-auto max-w-7xl">
      <RunShell id={id}>{children}</RunShell>
    </div>
  );
}
