// A per-process secret (owner 2026-10-19): the Marketing Setup page's key saves reach a workspace's
// /api/internal/setup-keys only from inside this process (server/front.ts), never over the network.
import {randomBytes} from 'node:crypto';
export const SETUP_SECRET=randomBytes(32).toString('hex');
