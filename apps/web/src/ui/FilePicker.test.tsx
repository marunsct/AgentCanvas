// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FileRef } from "../ir/files";
import { FilePicker, formatSize, refuse } from "./FilePicker";

const png = (name = "me.png") => new File([new Uint8Array(2048)], name, { type: "image/png" });
const ref = (over: Partial<FileRef> = {}): FileRef => ({ kind: "file", id: "fil_1", name: "me.png", media_type: "image/png", size: 2048, ...over });

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:preview");
  URL.revokeObjectURL = vi.fn();
});
afterEach(cleanup);

function Harness({ upload, accept, multiple }: { upload: (f: File) => Promise<FileRef>; accept?: string; multiple?: boolean }) {
  const [value, setValue] = useState<FileRef[]>([]);
  return <FilePicker label="photo" accept={accept} multiple={multiple} value={value} upload={upload} onChange={setValue} />;
}

describe("refuse", () => {
  it("says why a file cannot be attached before sending it", () => {
    expect(refuse(png())).toBeNull();
    expect(refuse({ name: "big.pdf", size: 11 * 1024 * 1024, type: "application/pdf" })).toMatch(/larger than 10 MB/);
    expect(refuse({ name: "a.txt", size: 0, type: "text/plain" })).toMatch(/empty/);
    expect(refuse({ name: "a.pdf", size: 5, type: "application/pdf" }, "image/*")).toMatch(/not an image/);
    expect(refuse(png(), "image/*")).toBeNull();
    expect(formatSize(2048)).toBe("2 KB");
  });
});

describe("FilePicker", () => {
  it("uploads a picked image and previews it", async () => {
    const upload = vi.fn(async () => ref());
    render(<Harness upload={upload} accept="image/*" />);
    fireEvent.change(screen.getByLabelText("photo file"), { target: { files: [png()] } });
    expect(await screen.findByAltText("Preview of me.png")).toHaveProperty("src", "blob:preview");
    // the thumbnail's 48 px square is its own: `file-preview` is a file's code in a Copilot proposal and a release
    const { className } = screen.getByAltText("Preview of me.png");
    const fs = await import("node:fs" as string); // vitest empties an imported stylesheet
    const css: string = fs.readFileSync("src/styles.css", "utf8");
    expect(css).toMatch(new RegExp(`\\.${className} \\{ width: 48px`));
    expect(css).not.toMatch(/\.file-preview \{[^}]*\bwidth/);
    expect(upload).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByLabelText("remove me.png"));
    expect(screen.queryByAltText("Preview of me.png")).toBeNull();
  });

  it("takes a dropped file", async () => {
    const upload = vi.fn(async () => ref({ id: "fil_2", name: "scan.pdf", media_type: "application/pdf" }));
    render(<Harness upload={upload} />);
    fireEvent.drop(screen.getByTestId("file-photo"), { dataTransfer: { files: [new File(["%PDF-1.7"], "scan.pdf", { type: "application/pdf" })] } });
    expect(await screen.findByText("scan.pdf")).toBeTruthy();
    expect(screen.queryByRole("img")).toBeNull(); // a PDF is a name, not a picture
  });

  it("shows no image for a file the server did not call an image", async () => {
    render(<Harness upload={async () => ref({ media_type: "text/plain" })} />);
    fireEvent.change(screen.getByLabelText("photo file"), { target: { files: [png()] } });
    await screen.findByText(/me.png/);
    expect(screen.queryByRole("img")).toBeNull();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });

  it("explains a refusal and does not send the file", async () => {
    const upload = vi.fn(async () => ref());
    render(<Harness upload={upload} accept="image/*" />);
    fireEvent.change(screen.getByLabelText("photo file"), { target: { files: [new File(["x"], "a.pdf", { type: "application/pdf" })] } });
    expect((await screen.findByRole("alert")).textContent).toMatch(/not an image/);
    expect(upload).not.toHaveBeenCalled();
  });

  it("shows the server's reason when the upload fails", async () => {
    render(<Harness upload={async () => { throw new Error("'a.exe': this kind of file is not accepted"); }} />);
    fireEvent.change(screen.getByLabelText("photo file"), { target: { files: [png("a.exe")] } });
    await waitFor(() => expect(screen.getByRole("alert").textContent).toMatch(/not accepted/));
  });

  it("keeps every file when one is dropped, or removed, while another is still being sent", async () => {
    const sending = new Map<string, () => void>();
    const upload = (f: File) => new Promise<FileRef>((r) => { sending.set(f.name, () => r(ref({ id: f.name, name: f.name, media_type: "text/plain" }))); });
    render(<Harness upload={upload} multiple />);
    const drop = (...names: string[]) => fireEvent.drop(screen.getByTestId("file-photo"), { dataTransfer: { files: names.map((n) => png(n)) } });
    drop("a.txt", "b.txt");
    drop("c.txt");
    sending.get("c.txt")!();
    await screen.findByText("c.txt");
    sending.get("a.txt")!();
    await screen.findByText("a.txt");
    expect(screen.queryByText("c.txt")).toBeTruthy(); // the slower drop took it away
    fireEvent.click(screen.getByLabelText("remove a.txt"));
    await waitFor(() => expect(sending.has("b.txt")).toBe(true));
    sending.get("b.txt")!();
    await screen.findByText("b.txt");
    expect(screen.queryByText("a.txt")).toBeNull(); // and brought a removed one back
    expect(screen.queryByText("c.txt")).toBeTruthy();
  });
});
