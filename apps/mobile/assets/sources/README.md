# Event source logos

The little icon on event cards that says where an event came from (Home's curated cards, the chat's event cards).

To add a logo:

1. Put a PNG here, at least 64 × 64 px, named after the source key:
   - `luma.png`
   - `muse.png`
   - `grok.png`
   - `seatgeek.png`
   - `choose_chicago.png`
   - `demo.png`
2. Add one line to `LOGOS` in `src/eventSources.ts`, for example:

   ```ts
   export const LOGOS: Partial<Record<string, Logo>> = {
     luma: { file: require("../assets/sources/luma.png"), fit: "contain" },
   };
   ```

`fit`: `"fill"` for a square logo with its own background (it fills the circle), `"contain"` for a logo on no
background or not square (it sits inside the circle on white, with room around it).

A source with no logo shows a small badge in its colour with a letter (`SOURCES` in the same file). The icon is
round, so a logo with its mark in the middle and some padding looks best. Logos are the brands' trademarks: add only
files the team has the right to use.
