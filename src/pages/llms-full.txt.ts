import type { APIRoute } from 'astro';
import { agentReference } from '../data/agent-reference.ts';

export const GET: APIRoute = () =>
  new Response(agentReference(), { headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
