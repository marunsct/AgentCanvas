// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FormPage } from "./FormPage";
import { fileValue, tokenFromPath } from "./form";

const info = {
  title: "Get in touch", description: "We answer within a day.", submit_label: "Send it",
  fields: [
    { name: "who", label: "Your name", type: { type: "string", title: "Your name" } },
    { name: "count", label: "How many", type: { type: "integer", title: "How many" } },
    { name: "photo", label: "A photo", type: { type: "object", format: "file", title: "A photo" }, file: true, accept: "image/*" },
  ],
};
let sent: { url: string; init?: RequestInit }[] = [];

beforeEach(() => {
  sent = [];
  history.replaceState(null, "", "/f/fm_tok123");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    sent.push({ url, init });
    if (url.includes("fm_gone")) return new Response(JSON.stringify({ detail: "nope" }), { status: 404 });
    if (init?.method === "POST") return new Response(JSON.stringify({ message: "Thanks, Ada!" }), { status: 202 });
    return new Response(JSON.stringify(info), { status: 200 });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("a form's public page (HELP-4)", () => {
  it("reads the token from the page's path", () => {
    expect(tokenFromPath("/f/fm_abcDEF-_1")).toBe("fm_abcDEF-_1");
    expect(tokenFromPath("/f/abc")).toBeNull();
    expect(tokenFromPath("/f/fm_abc/x")).toBeNull();
  });

  it("asks for the fields by their labels and sends them, without the signed-in user's token", async () => {
    render(<FormPage />);
    expect(await screen.findByRole("heading", { name: "Get in touch" })).toBeTruthy();
    expect(screen.getByText("We answer within a day.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Your name/), { target: { value: "Ada" } });
    fireEvent.change(screen.getByLabelText(/How many/), { target: { value: "3" } });
    const png = new File([new Uint8Array([137, 80, 78, 71])], "me.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("A photo"), { target: { files: [png] } });
    fireEvent.click(screen.getByRole("button", { name: "Send it" }));
    expect((await screen.findByTestId("form-done")).textContent).toBe("Thanks, Ada!");
    const post = sent.find((s) => s.init?.method === "POST")!;
    expect(post.url).toBe("/api/v1/forms/fm_tok123");
    expect(post.init?.credentials).toBe("omit");
    expect(JSON.parse(String(post.init?.body))).toEqual({
      values: { who: "Ada", count: 3, photo: { name: "me.png", data: "iVBORw==" } }, website: "",
    });
    expect(new Headers(post.init?.headers).get("authorization")).toBeNull();
  });

  it("shows a field's choices in a list and a date in the browser's date box", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      sent.push({ url, init });
      if (init?.method === "POST") return new Response(JSON.stringify({ message: "Thanks" }), { status: 202 });
      return new Response(JSON.stringify({ ...info, fields: [
        { name: "size", label: "Size", type: { type: "string", enum: ["S", "M"], title: "Size" }, required: true },
        { name: "day", label: "Day", type: { type: "string", title: "Day" }, input: "date" },
      ] }), { status: 200 });
    }));
    render(<FormPage />);
    const size = await screen.findByLabelText(/Size/) as HTMLSelectElement;
    expect([...size.options].map((o) => o.text)).toEqual(["Choose…", "S", "M"]);
    expect(size.required).toBe(true);
    fireEvent.change(size, { target: { value: "M" } });
    const day = screen.getByLabelText(/Day/) as HTMLInputElement;
    expect(day.type).toBe("date");
    fireEvent.change(day, { target: { value: "2027-02-28" } });
    fireEvent.click(screen.getByRole("button", { name: "Send it" }));
    await screen.findByTestId("form-done");
    expect(JSON.parse(String(sent.find((s) => s.init?.method === "POST")!.init?.body)).values).toEqual({ size: "M", day: "2027-02-28" });
  });

  it("says in words that the form could not be sent and keeps the answers, until they are sent", async () => {
    const { useInputDrafts } = await import("../run/InputForm");
    const online = fetch;
    render(<FormPage />);
    fireEvent.change(await screen.findByLabelText(/Your name/), { target: { value: "Ada" } });
    fireEvent.change(screen.getByLabelText(/How many/), { target: { value: "3" } });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    fireEvent.click(screen.getByRole("button", { name: "Send it" }));
    expect(await screen.findByText(/Could not reach the service/)).toBeTruthy();
    expect((screen.getByLabelText(/Your name/) as HTMLInputElement).value).toBe("Ada");
    expect(Object.keys(useInputDrafts.getState().byWf["form:fm_tok123"])).toEqual(["who", "count"]);
    vi.stubGlobal("fetch", online);
    fireEvent.click(screen.getByRole("button", { name: "Send it" }));
    await screen.findByTestId("form-done");
    expect(useInputDrafts.getState().byWf["form:fm_tok123"]).toEqual({}); // a shared computer
  });

  it("asks for a short answer in one line, an address as one, and a longer text in a box", async () => {
    const field = (name: string, input: string | null) => ({ name, label: name, type: { type: "string" }, input });
    const asks = { ...info, fields: [field("name", "line"), field("email", "email"), field("request", null)] };
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(asks), { status: 200 })));
    render(<FormPage />);
    expect(((await screen.findByLabelText("name")) as HTMLInputElement).type).toBe("text");
    expect(screen.getByLabelText("name").tagName).toBe("INPUT");
    expect((screen.getByLabelText("email") as HTMLInputElement).type).toBe("email");
    expect(screen.getByLabelText("request").tagName).toBe("TEXTAREA");
  });

  it("does not send while a needed field is empty, and shows what the server says is missing", async () => {
    const asks = { ...info, fields: [{ name: "email", label: "Your address", type: { type: "string", title: "Your address" }, input: "email", required: true },
      { name: "note", label: "A note", type: { type: "string", title: "A note" } }] };
    const posts = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method !== "POST") return new Response(JSON.stringify(asks), { status: 200 });
      posts();
      return new Response(JSON.stringify({ detail: "'Your address' is needed" }), { status: 422 });
    }));
    render(<FormPage />);
    const address = (await screen.findByLabelText(/Your address/)) as HTMLInputElement;
    expect([address.required, (screen.getByLabelText("A note") as HTMLTextAreaElement).required]).toEqual([true, false]);
    fireEvent.click(screen.getByRole("button", { name: "Send it" }));
    expect(posts).not.toHaveBeenCalled(); // the browser asks for it
    fireEvent.submit(address.form!);
    expect((await screen.findByRole("alert")).textContent).toBe("'Your address' is needed");
  });

  it("says when the form is closed", async () => {
    history.replaceState(null, "", "/f/fm_gone");
    render(<FormPage />);
    expect((await screen.findByRole("alert")).textContent).toContain("does not exist or is closed");
  });

  it("refuses a file larger than an upload may be", async () => {
    const big = { name: "huge.bin", size: 11 * 1024 * 1024 } as File;
    await expect(fileValue(big)).rejects.toThrow("larger than 10 MB");
  });
});
