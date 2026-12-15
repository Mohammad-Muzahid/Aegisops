import { expect, test } from "vitest";
import { vat } from "./price.js";

test("vat is 5%", () => {
  expect(vat(100)).toBe(5);
});
