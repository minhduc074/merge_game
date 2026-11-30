import { describe, expect, it } from "vitest";
import { DEFAULT_GAME_CONFIG, validateGameConfigPayload } from "../src/modules/game-config/config-schema";

describe("validateGameConfigPayload", () => {
  it("accepts the bundled default config", () => {
    expect(validateGameConfigPayload(DEFAULT_GAME_CONFIG)).toEqual([]);
  });

  it("rejects generator weights that do not sum to 100", () => {
    const payload = structuredClone(DEFAULT_GAME_CONFIG);
    payload.generators.gen_fruit_1.spawnTable[0].weight = 75;
    expect(validateGameConfigPayload(payload)).toContain(
      "generators.gen_fruit_1.spawnTable weights must sum to 100 (got 99)",
    );
  });

  it("rejects unknown generators and items", () => {
    const payload = structuredClone(DEFAULT_GAME_CONFIG) as unknown as Record<string, unknown>;
    payload.generators = {
      gen_unknown: { maxCharges: 6, spawnTable: [{ itemId: "fruit_1", weight: 100 }] },
    };
    expect(validateGameConfigPayload(payload)).toContain("generators.gen_unknown: unknown generator id");

    const badItem = structuredClone(DEFAULT_GAME_CONFIG);
    badItem.generators.gen_fruit_1.spawnTable[0].itemId = "unknown_item";
    expect(validateGameConfigPayload(badItem).join("\n")).toContain("itemId is unknown");
  });

  it("rejects invalid order tier window settings", () => {
    const payload = structuredClone(DEFAULT_GAME_CONFIG);
    payload.orders.tierWindow = 0;
    payload.orders.tierLevelSpan = 4;
    const errors = validateGameConfigPayload(payload);
    expect(errors).toContain("orders.tierWindow must be 1..10");
    expect(errors).toContain("orders.tierLevelSpan must be 5..100");
  });

  it("rejects invalid order count weights and brackets", () => {
    const payload = structuredClone(DEFAULT_GAME_CONFIG);
    payload.orders.countWeights.one = 50;
    payload.rewards.miniEnergyBrackets = [[100, 10], [50, 10]];
    const errors = validateGameConfigPayload(payload);
    expect(errors).toContain("orders.countWeights must sum to 100");
    expect(errors.join("\n")).toContain("starting points must strictly increase");
  });

  it("accepts per-chain order tier table overrides", () => {
    const payload = structuredClone(DEFAULT_GAME_CONFIG);
    payload.orders.tierTables = {
      fruit: [
        { fromLevel: 1, minTier: 1, maxTier: 4 },
        { fromLevel: 10, minTier: 4, maxTier: 7 },
      ],
      rare: [{ fromLevel: 20, minTier: 3, maxTier: 3 }],
    };
    expect(validateGameConfigPayload(payload)).toEqual([]);
  });

  it("rejects invalid order tier table overrides", () => {
    const payload = structuredClone(DEFAULT_GAME_CONFIG);
    payload.orders.tierTables = {
      fruit: [
        { fromLevel: 1, minTier: 8, maxTier: 7 },
        { fromLevel: 1, minTier: 1, maxTier: 12 },
      ],
      rare: [{ fromLevel: 0, minTier: 1, maxTier: 4 }],
    };
    const errors = validateGameConfigPayload(payload);
    expect(errors).toContain("orders.tierTables.fruit[0].minTier must be <= maxTier");
    expect(errors).toContain("orders.tierTables.fruit[1].fromLevel must not duplicate another row");
    expect(errors).toContain("orders.tierTables.fruit[1].maxTier must be 1..11");
    expect(errors).toContain("orders.tierTables.rare[0].fromLevel must be 1..100");
    expect(errors).toContain("orders.tierTables.rare[0].maxTier must be 1..3");
  });
});
