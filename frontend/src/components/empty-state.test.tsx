import { render, screen } from "@testing-library/react";
import { Activity } from "lucide-react";
import { expect, test } from "vitest";

import { EmptyState } from "@/components/empty-state";

test("the empty screen says what belongs there", () => {
  render(
    <EmptyState icon={Activity} title="No changes yet">
      When a page changes, it shows up here.
    </EmptyState>,
  );
  expect(screen.getByRole("heading", { name: "No changes yet" })).toBeVisible();
  expect(screen.getByText("When a page changes, it shows up here.")).toBeVisible();
});
