#!/usr/bin/env node
'use strict';
/**
 * office_tag.js (Agent Org router, BETA): in a WilsonWorks Workspace, the office shows the chat's lead seat.
 *
 *   node office_tag.js <workspace_dir> <session_id> <seat> [transcript_path]
 *
 * Uses the Workspace's own callsign.js (read, never edited): onSessionStart with { WORKSPACE_SEAT: seat } keeps the
 * chat's callsign and records its seat, the path a session started into a seat already takes.
 * Prints {"name": "<callsign>"} or {}. Never throws; always exits 0. lead_router.py calls it only when it has found
 * a Workspace office.
 */
const fs = require('fs');
const path = require('path');

function main() {
  const [ws, sid, seat, transcript] = process.argv.slice(2);
  if (!ws || !sid || !/^[A-Za-z0-9-]{1,80}$/.test(sid) || !/^[a-z0-9-]{1,60}$/.test(String(seat || ''))) return {};
  const C = require(path.join(ws, '.claude', 'hooks', 'callsign.js'));
  const home = require(path.join(ws, 'src', 'server', 'home.js')).homeDir();
  const machine = require(path.join(ws, 'src', 'server', 'geography.js')).thisMachine();
  const payload = { session_id: sid };
  if (transcript && fs.existsSync(transcript)) payload.transcript_path = transcript;
  const name = C.onSessionStart(home, payload, machine, { WORKSPACE_SEAT: seat });
  return name ? { name: String(name) } : {};
}

let out = {};
try { out = main() || {}; } catch (_) { out = {}; }
try { fs.writeSync(1, JSON.stringify(out)); } catch (_) { /* nothing */ }
process.exit(0);
