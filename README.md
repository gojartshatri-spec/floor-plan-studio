# Floor Plan Studio

Site, feasibility check and floor plan generator in one page.

**Live:** https://gojartshatri-spec.github.io/floor-plan-studio/

- Site: draw the plot on a satellite map, paste corner coordinates, or trace a screenshot; load neighbouring buildings from OpenStreetMap.
- Check: buildable area, floors, units, parking, profit, cash flow, neighbours, carbon and energy; auto-search for the best options; client PDF and report pack.
- Plan, 3D, Sections, Elevations, Sheets: generate house or apartment-building layouts and export DXF, IFC, PDF and Archicad JSON.

Work is saved in the browser you use.

## Plan IQ

- **Rule pack:** the default is "European good practice". Room and unit sizes follow NDSS and Neufert, and the checks also enforce design logic: no through-bedrooms, no entrance straight into a bedroom or bath, bedrooms off a hall when there are 2+ bedrooms, kitchen next to living, wet rooms grouped, rooms no longer than 2.2:1, and walls aligned.
- **Learned critic:** room shares, room proportions and door patterns were fitted on [ResPlan](https://github.com/m-agour/ResPlan) (Agour et al., CC BY 4.0, 16,607 plans). Only the summary statistics are embedded. The fitting scripts are in `tools/planiq/`.
- **Smart unit types:** hundreds of corridor-unit layouts are searched and scored against the rules and the critic. Each unit has a wet zone on the corridor side, an inner hall, and bedrooms and living on the facade. Use "Re-learn unit types" in Checks to rerun the search.
