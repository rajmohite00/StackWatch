import { describe, expect, it } from "vitest";
import { can, hasMinRole } from "@/lib/permissions";

describe("permissions", () => {
  it("enforces role hierarchy owner > admin > member > viewer", () => {
    expect(hasMinRole("owner", "admin")).toBe(true);
    expect(hasMinRole("admin", "owner")).toBe(false);
    expect(hasMinRole("member", "member")).toBe(true);
    expect(hasMinRole("viewer", "member")).toBe(false);
  });

  it("maps PRD capabilities to minimum roles", () => {
    expect(can("admin", "approve_pr")).toBe(true);
    expect(can("member", "approve_pr")).toBe(false);
    expect(can("member", "manage_monitors")).toBe(true);
    expect(can("viewer", "manage_monitors")).toBe(false);
    expect(can("owner", "manage_org_owner")).toBe(true);
    expect(can("admin", "manage_org_owner")).toBe(false);
    expect(can(null, "view_workspace")).toBe(false);
  });
});
