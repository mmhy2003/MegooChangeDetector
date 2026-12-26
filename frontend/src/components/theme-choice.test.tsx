import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ThemeProvider } from "next-themes";
import { expect, test } from "vitest";

import { ThemeChoice } from "@/components/theme-choice";

test("theme choice offers Device, Light and Dark, and applies it", async () => {
  render(
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem>
      <ThemeChoice />
    </ThemeProvider>,
  );
  expect(screen.getAllByRole("radio").map((radio) => radio.getAttribute("value"))).toEqual(["system", "light", "dark"]);
  expect(await screen.findByRole("radio", { name: "Device" })).toBeChecked();

  await userEvent.click(screen.getByRole("radio", { name: "Dark" }));
  expect(document.documentElement).toHaveClass("dark");
  await userEvent.click(screen.getByRole("radio", { name: "Light" }));
  expect(document.documentElement).not.toHaveClass("dark");
});
