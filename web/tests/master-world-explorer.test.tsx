import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { WorldPlaceExplorer } from "@/components/global-intelligence/world-place-explorer";
import { sameOperationPlace, parseWorldPlace, validCoordinates, continentForPlace, worldCountryGroups } from "@/lib/world-explorer";
const api = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api-request", () => ({ apiFetch: api }));
describe("Global geographic discovery", () => {
  it("includes all 249 ISO territories, without requesting a provider automatically", () => {
    api.mockClear();
    render(<WorldPlaceExplorer locale="en" places={[]} onSelect={vi.fn()} onSelectOperation={vi.fn()}/>);
    expect(within(screen.getByLabelText("Search country")).getAllByRole("option")).toHaveLength(250);
    fireEvent.change(screen.getByLabelText("City or public address"), {target:{value:"Wellington"}});
    expect(api).not.toHaveBeenCalled();
  });
  it("navigates arbitrary valid coordinates without creating an operation", () => {
    const onSelect=vi.fn(), onSelectOperation=vi.fn();
    render(<WorldPlaceExplorer locale="en" places={[]} onSelect={onSelect} onSelectOperation={onSelectOperation}/>);
    fireEvent.change(screen.getByLabelText("Latitude"), {target:{value:"-41.2"}});
    fireEvent.change(screen.getByLabelText("Longitude"), {target:{value:"174.7"}});
    fireEvent.click(screen.getByRole("button",{name:"Go to coordinates"}));
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({latitude:-41.2, longitude:174.7, source:"manual_coordinates"}));
    expect(onSelectOperation).not.toHaveBeenCalled();
  });
  it("calls configured backend only after submission and distinguishes provider results", async () => {
    const onSelect=vi.fn(), onSelectOperation=vi.fn();
    api.mockResolvedValueOnce({ok:true,json:async()=>({places:[{name:"Nairobi, Kenya",country:"Kenya",country_code:"KE",latitude:-1.29,longitude:36.82,source:"configured_geographic_provider"}]})});
    render(<WorldPlaceExplorer locale="en" places={[]} onSelect={onSelect} onSelectOperation={onSelectOperation}/>);
    fireEvent.change(screen.getByLabelText("City or public address"),{target:{value:"Nairobi"}});
    fireEvent.change(screen.getByLabelText("Search country"),{target:{value:"KE"}});
    fireEvent.click(screen.getByRole("button",{name:"Worldwide search"}));
    await waitFor(()=>expect(screen.getByText("Nairobi, Kenya")).toBeTruthy());
    fireEvent.click(screen.getByText("Nairobi, Kenya"));
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({country_code:"KE"}));
    expect(onSelectOperation).not.toHaveBeenCalled();
  });
  it("does not merge same-name cities in distinct countries", () => {
    expect(sameOperationPlace({city:"Paris",country:"FR",latitude:48.86,longitude:2.35},{city:"Paris",country:"US",latitude:33.66,longitude:-95.55})).toBe(false);
    expect(sameOperationPlace({city:"Paris",country:"FR",latitude:48.86,longitude:2.35},{city:"Paris",country:"France",latitude:48.87,longitude:2.36})).toBe(true);
    expect(validCoordinates(91,0)).toBe(false);
    expect(parseWorldPlace({name:"Invalid",country:"CA",latitude:99,longitude:0})).toBeNull();
    expect(continentForPlace("NZ","en")).toBeTruthy();
    expect(continentForPlace("CA","en")).not.toEqual(continentForPlace("BR","en"));
    expect(worldCountryGroups("en").filter(g=>g.key !== "antarctica")).toHaveLength(6);
    expect(new Set(worldCountryGroups("en").flatMap(g=>g.options.map(c=>c.code))).size).toBe(249);
  });
});
