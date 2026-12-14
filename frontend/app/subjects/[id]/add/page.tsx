"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import ErrorCard from "@/components/ErrorCard";
import OnboardingShell from "@/components/onboarding/OnboardingShell";
import UploadPanel from "@/components/onboarding/UploadPanel";
import { getJson } from "@/lib/api";
import type { FileSaved, Source, SubjectSummary } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";

type Loaded = { subjects: SubjectSummary[]; subject: SubjectSummary; sources: Source[] };

/** Add source: the onboarding upload screen in "add to {subject}" mode, as `ebb add`. */
export default function AddSource() {
  const { id } = useParams<{ id: string }>();
  const { loaded, retry } = useLoad<Loaded>(async (signal) => {
    const [subjects, sources] = await Promise.all([
      getJson<SubjectSummary[]>("/subjects", signal),
      getJson<Source[]>(`/subjects/${id}/sources`, signal),
    ]);
    const subject = subjects.find((s) => s.id === id);
    return subject ? { subjects, subject, sources } : "missing";
  }, id);
  // Concepts the files saved here added, so the sidebar's count keeps up without a reload.
  const [added, setAdded] = useState(0);

  if (loaded === null || loaded === "missing" || loaded === "failed") {
    return (
      <OnboardingShell subjects={[]} eyebrow="Sources" title="Add notes" lede="">
        {loaded === "missing" && <ErrorCard title="Not found." />}
        {loaded === "failed" && (
          <ErrorCard
            title="Couldn't load this subject's sources."
            action={{ label: "Retry", onClick: retry }}
          />
        )}
      </OnboardingShell>
    );
  }
  return (
    <OnboardingShell
      subjects={loaded.subjects.map((s) => (s.id === id ? { ...s, concept_count: s.concept_count + added } : s))}
      eyebrow={`Sources · ${loaded.subject.name}`}
      title={`Add notes to ${loaded.subject.name}`}
      lede="One file at a time. Each is saved as soon as its concepts are found, so every grade can cite it."
    >
      <UploadPanel
        mode="add"
        subject={loaded.subject}
        sources={loaded.sources}
        onSaved={(saved: FileSaved) => setAdded((n) => n + saved.fresh.length)}
      />
    </OnboardingShell>
  );
}
