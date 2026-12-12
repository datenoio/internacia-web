import type { APIRoute } from 'astro';
import { json } from '../../../lib/api';
import { currentEdges } from '../../../lib/data';
import { meta } from '../../../lib/meta';

// Current members of each intblock, for the count mode of the map explorer (/explore/map/,
// ?mode=count), loaded when the reader picks that mode. Not part of the API: the edges of
// /api/v1/memberships.json without status, joining date and role, which the count does not use
// (about 50 KB gzip instead of 380 KB with v5.3.0). check_site.py compares the two.
//   { "<intblock ID>": ["<country or territory code>", ...], ... }
export const GET: APIRoute = () => {
  const data: Record<string, string[]> = {};
  for (const [block, code] of currentEdges()) (data[block] ??= []).push(code);
  return json({ data_version: meta.data.version, data }, false);
};
