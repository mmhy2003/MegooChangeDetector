import "@testing-library/jest-dom/vitest";
import { vi } from "vitest";

// jsdom has no screen, so it can't answer questions about it.
window.matchMedia = vi.fn().mockImplementation((query: string) => ({
  matches: false,
  media: query,
  addEventListener: vi.fn(),
  removeEventListener: vi.fn(),
  addListener: vi.fn(),
  removeListener: vi.fn(),
}));
