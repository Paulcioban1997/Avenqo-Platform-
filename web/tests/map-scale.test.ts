import { describe, expect, it } from "vitest";
import { clusterPoints, suggestMapScale } from "@/components/global-intelligence/map-scale";

describe("tenant activity map scale", () => {
  it("uses world scale when no stored coordinates exist", () => {
    expect(suggestMapScale([])).toEqual({ scale: "world", center: null, span: 360 });
  });

  it("fits a single city cluster without inventing extra points", () => {
    const fitted = suggestMapScale([
      { latitude: 45.5017, longitude: -73.5673 },
      { latitude: 45.508, longitude: -73.587 },
    ]);
    expect(fitted.scale).toBe("address");
    expect(fitted.center?.latitude).toBeCloseTo(45.50485, 4);
  });

  it("clusters nearby authorized points and keeps members", () => {
    const clusters = clusterPoints(
      [
        { id: "a", latitude: 45.5, longitude: -73.56 },
        { id: "b", latitude: 45.51, longitude: -73.57 },
        { id: "c", latitude: 48.85, longitude: 2.35 },
      ],
      1,
    );
    expect(clusters).toHaveLength(2);
    expect(clusters.some((cluster) => cluster.count === 2)).toBe(true);
  });
});
