import { useRef, useState } from "react";
import type { FormEvent } from "react";

import { Button } from "../../design-system/primitives/Button";
import { Field, Input } from "../../design-system/primitives/form";
import { Text } from "../../design-system/primitives/typography";
import { attachScreenshot } from "../routes/batchRequests";
import type { BatchRequest } from "../routes/batchRequests";

import "./BatchScreenshots.css";

/**
 * Screenshots on a delivered batch: the Customer attaches what their dialer
 * found in the batch's files, such as the duplicate count per file, and the
 * operator reads the same images on the batch. The backend keeps PNG, JPEG,
 * and WebP images up to 10 MB, ten per batch.
 */

const MAX_SCREENSHOTS = 10;
const MAX_BYTES = 10 * 1024 * 1024;

/** Thumbnails that open the full image in a new tab. */
export function BatchScreenshotList({
  screenshots,
  label,
}: {
  screenshots: { id: string; filename: string; href: string }[];
  label: string;
}) {
  if (!screenshots.length) return null;
  return (
    <ul className="batch-screenshots" aria-label={label}>
      {screenshots.map((shot) => (
        <li key={shot.id}>
          <a
            className="batch-screenshots__link"
            href={shot.href}
            target="_blank"
            rel="noopener noreferrer"
          >
            <img className="batch-screenshots__image" src={shot.href} alt={shot.filename} loading="lazy" />
            <span className="batch-screenshots__name">{shot.filename}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}

export function AttachScreenshotForm({
  batch,
  onAttached,
}: {
  batch: BatchRequest;
  onAttached: (batch: BatchRequest) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [sent, setSent] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const count = batch.screenshots?.length ?? 0;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setSent("");
    if (!file) {
      setError("Choose a screenshot to attach.");
      input.current?.focus();
      return;
    }
    if (file.size > MAX_BYTES) {
      setError("Screenshots must be 10 MB or smaller.");
      input.current?.focus();
      return;
    }
    setError("");
    setBusy(true);
    try {
      const updated = await attachScreenshot(batch.id, file);
      setFile(null);
      if (input.current) input.current.value = "";
      setSent("Screenshot attached. Noah sees it with this batch.");
      onAttached(updated);
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : "We could not attach this screenshot. Please try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  if (count >= MAX_SCREENSHOTS) {
    return (
      <Text size="sm" tone="muted" role="status">
        {sent || `This batch has the most screenshots it can hold (${MAX_SCREENSHOTS}).`}
      </Text>
    );
  }
  return (
    <form className="batch-screenshots-form" onSubmit={(event) => void submit(event)} noValidate>
      <Field label="Screenshot" {...(error ? { error } : {})}>
        <Input
          ref={input}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={(event) => {
            setFile(event.currentTarget.files?.[0] ?? null);
            setError("");
          }}
        />
      </Field>
      <div>
        <Button type="submit" variant="secondary" busy={busy} busyLabel="Attaching…">
          Attach screenshot
        </Button>
      </div>
      <Text size="xs" tone="muted" role="status">
        {sent || "PNG, JPEG, or WebP, up to 10 MB."}
      </Text>
    </form>
  );
}
