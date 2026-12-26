// The worker's entry point. The page creates the Worker from the built worker.js (ADR-013).
import createModule from './equilibrium.mjs';
import { createHost } from './host.ts';
import type { HostPort } from './host.ts';
import type { ToWorker } from './protocol.ts';

const port: HostPort = { post: (message) => self.postMessage(message), onmessage: null };
createHost(port, createModule);
self.addEventListener('message', (event: MessageEvent<ToWorker>) => port.onmessage?.(event.data));
