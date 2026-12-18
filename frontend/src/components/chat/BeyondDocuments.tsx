/**
 * The optional "Beyond your documents" section: the model's own general knowledge,
 * shown apart from the cited answer, with no citation chips, and labelled as unchecked.
 */
export function BeyondDocuments({ text }: { text: string }) {
  return (
    <section
      aria-label="Beyond your documents"
      className="max-w-[68ch] rounded-lg border border-dashed border-amber-300 bg-amber-50/40 px-4 py-3"
    >
      <h3 className="flex items-center gap-2 text-[13px] font-medium text-amber-900">
        <span className="size-1.5 rounded-full bg-amber-500" aria-hidden="true" />
        Beyond your documents
      </h3>
      <p className="mt-0.5 text-xs text-amber-800/80">
        From the model&apos;s general knowledge — not checked against your documents, and may be out
        of date.
      </p>
      <p className="mt-2 text-[14.5px] leading-[1.7] whitespace-pre-wrap text-zinc-700">{text}</p>
    </section>
  )
}
