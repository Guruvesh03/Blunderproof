import { describe, expect, it, vi } from "vitest";
import { handleReviewKeyDown, scrollRowWithin, type ReviewKeyOptions } from "./scroll";

function makeBaseOpts(): ReviewKeyOptions {
  return {
    onFlip: vi.fn(),
    onToggleFocus: vi.fn(),
    onExitFullscreen: vi.fn(),
    onExitFocus: vi.fn(),
    onExitPreview: vi.fn(),
    onPreviewPrev: vi.fn(),
    onPreviewNext: vi.fn(),
    onToggleAutoPlay: vi.fn(),
    onPrevPly: vi.fn(),
    onNextPly: vi.fn(),
    onFirstPly: vi.fn(),
    onLastPly: vi.fn(),
    onPrevKeyMoment: vi.fn(),
    onNextKeyMoment: vi.fn(),
  };
}

function makeKeyEvent(key: string, target: HTMLElement): KeyboardEvent {
  const evt = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
  Object.defineProperty(evt, "target", { value: target, enumerable: true });
  return evt;
}

describe("scrollRowWithin", () => {
  it("scrolls only the container scrollTop downward and never calls scrollIntoView or window scroll", () => {
    const container = document.createElement("div");
    const row = document.createElement("button");
    container.appendChild(row);

    Object.defineProperty(container, "clientHeight", { value: 100 });
    container.scrollTop = 0;
    container.getBoundingClientRect = () =>
      ({ top: 50, bottom: 150, height: 100, left: 0, right: 200, width: 200, x: 0, y: 50, toJSON: () => ({}) }) as DOMRect;
    row.getBoundingClientRect = () =>
      ({ top: 210, bottom: 240, height: 30, left: 0, right: 200, width: 200, x: 0, y: 210, toJSON: () => ({}) }) as DOMRect;

    const scrollIntoViewSpy = vi.fn();
    row.scrollIntoView = scrollIntoViewSpy;
    const prevWindowY = window.scrollY;

    const changed = scrollRowWithin(container, row);
    expect(changed).toBe(true);
    // rowTopInContainer = 210 - 50 + 0 = 160; rowBottom = 190; clientHeight = 100 => scrollTop = 90
    expect(container.scrollTop).toBe(90);
    expect(scrollIntoViewSpy).not.toHaveBeenCalled();
    expect(window.scrollY).toBe(prevWindowY);
  });

  it("scrolls container scrollTop upward when row is above visible viewport", () => {
    const container = document.createElement("div");
    const row = document.createElement("button");
    container.appendChild(row);

    Object.defineProperty(container, "clientHeight", { value: 100 });
    container.scrollTop = 120;
    container.getBoundingClientRect = () =>
      ({ top: 50, bottom: 150, height: 100, left: 0, right: 200, width: 200, x: 0, y: 50, toJSON: () => ({}) }) as DOMRect;
    row.getBoundingClientRect = () =>
      ({ top: 10, bottom: 40, height: 30, left: 0, right: 200, width: 200, x: 0, y: 10, toJSON: () => ({}) }) as DOMRect;

    const changed = scrollRowWithin(container, row);
    expect(changed).toBe(true);
    // rowTopInContainer = 10 - 50 + 120 = 80 < 120 => scrollTop = 80
    expect(container.scrollTop).toBe(80);
  });

  it("does not change scrollTop when row is already visible", () => {
    const container = document.createElement("div");
    const row = document.createElement("button");
    container.appendChild(row);

    Object.defineProperty(container, "clientHeight", { value: 100 });
    container.scrollTop = 40;
    container.getBoundingClientRect = () =>
      ({ top: 50, bottom: 150, height: 100, left: 0, right: 200, width: 200, x: 0, y: 50, toJSON: () => ({}) }) as DOMRect;
    row.getBoundingClientRect = () =>
      ({ top: 70, bottom: 100, height: 30, left: 0, right: 200, width: 200, x: 0, y: 70, toJSON: () => ({}) }) as DOMRect;

    expect(scrollRowWithin(container, row)).toBe(false);
    expect(container.scrollTop).toBe(40);
  });
});

describe("handleReviewKeyDown", () => {
  it("calls preventDefault for handled navigation keys on body", () => {
    const opts = makeBaseOpts();
    for (const key of [" ", "ArrowLeft", "ArrowRight", "Home", "End", "n", "p", "f", "z"]) {
      const evt = makeKeyEvent(key, document.body);
      const handled = handleReviewKeyDown(evt, opts);
      expect(handled).toBe(true);
      expect(evt.defaultPrevented).toBe(true);
    }
    expect(opts.onToggleAutoPlay).toHaveBeenCalledTimes(1);
    expect(opts.onPrevPly).toHaveBeenCalledTimes(1);
    expect(opts.onNextPly).toHaveBeenCalledTimes(1);
    expect(opts.onFirstPly).toHaveBeenCalledTimes(1);
    expect(opts.onLastPly).toHaveBeenCalledTimes(1);
    expect(opts.onNextKeyMoment).toHaveBeenCalledTimes(1);
    expect(opts.onPrevKeyMoment).toHaveBeenCalledTimes(1);
    expect(opts.onFlip).toHaveBeenCalledTimes(1);
    expect(opts.onToggleFocus).toHaveBeenCalledTimes(1);
  });

  it("ignores keys when target is an input, textarea, select, or contenteditable", () => {
    const opts = makeBaseOpts();
    const editable = document.createElement("div");
    Object.defineProperty(editable, "isContentEditable", { value: true });

    for (const el of [
      document.createElement("input"),
      document.createElement("textarea"),
      document.createElement("select"),
      editable,
    ]) {
      const evt = makeKeyEvent(" ", el);
      expect(handleReviewKeyDown(evt, opts)).toBe(false);
      expect(evt.defaultPrevented).toBe(false);
    }
    expect(opts.onToggleAutoPlay).not.toHaveBeenCalled();
  });

  it("does not double-handle Space when a button has focus", () => {
    const opts = makeBaseOpts();
    const btn = document.createElement("button");
    const evt = makeKeyEvent(" ", btn);
    expect(handleReviewKeyDown(evt, opts)).toBe(false);
    expect(evt.defaultPrevented).toBe(false);
    expect(opts.onToggleAutoPlay).not.toHaveBeenCalled();
  });

  it("exits fullscreen first on Escape, then exits Focus mode", () => {
    const opts = makeBaseOpts();
    const fsEvt = makeKeyEvent("Escape", document.body);
    expect(handleReviewKeyDown(fsEvt, { ...opts, isFullscreen: true, isFocusMode: true })).toBe(true);
    expect(opts.onExitFullscreen).toHaveBeenCalledTimes(1);
    expect(opts.onExitFocus).not.toHaveBeenCalled();

    const focusEvt = makeKeyEvent("Escape", document.body);
    expect(handleReviewKeyDown(focusEvt, { ...opts, isFullscreen: false, isFocusMode: true })).toBe(true);
    expect(opts.onExitFocus).toHaveBeenCalledTimes(1);
  });
});
