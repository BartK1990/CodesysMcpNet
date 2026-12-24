// Regenerates the web UI screenshots used by the documentation.
//
//   1. Start the server:   dotnet run --project CodesysMcpServer.Web --launch-profile CodesysMcpServer
//   2. From docs/:         npm run screenshots
//
// The page itself (HTML, CSS, version badge, Swagger UI) comes from the running server.
// The CODESYS-dependent API responses (settings, profiles, session, structure, file
// browser) are replaced with the sample data below, so the screenshots look the same on any
// machine — with or without CODESYS installed. Set BASE_URL to use another address and
// CHROMIUM_PATH to use a specific Chromium binary.
import { chromium } from 'playwright';
import { mkdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const BASE_URL = process.env.BASE_URL ?? 'http://127.0.0.1:5088';
const OUT_DIR = fileURLToPath(new URL('../src/assets/screenshots/', import.meta.url));

const EXE = 'C:\\Program Files\\CODESYS 3.5.21.30\\CODESYS\\Common\\CODESYS.exe';
const PROJECT_DIR = 'C:\\Projects\\Conveyor';
const PROJECT = `${PROJECT_DIR}\\Conveyor.project`;
const PACKAGING = 'C:\\Projects\\Packaging\\Packaging.project';
const PALLETIZER = 'C:\\Projects\\Palletizer\\Palletizer.project';

const minutesAgo = (m) => new Date(Date.now() - m * 60_000).toISOString();

const settings = {
  executablePath: EXE,
  projectPath: PROJECT,
  profile: 'CODESYS V3.5 SP21 Patch 3',
  executableExists: true,
  projectExists: true,
  maxProjects: 1,
  maxProjectsLimit: 10,
  additionalProjects: [],
};

// Max projects raised to 3, with two projects next to the default one.
const multiSettings = {
  ...settings,
  maxProjects: 3,
  additionalProjects: [
    { path: PACKAGING, exists: true },
    { path: PALLETIZER, exists: true },
  ],
};

const projectList = (s) => [
  { name: 'Conveyor', path: s.projectPath, isDefault: true, exists: true, session: 'ready' },
  ...s.additionalProjects.map((p) => ({
    name: p.path.split('\\').pop().replace(/\.project$/, ''), path: p.path, isDefault: false, exists: p.exists, session: 'ready',
  })),
];

const profiles = [
  { name: 'CODESYS V3.5 SP20 Patch 0' },
  { name: 'CODESYS V3.5 SP21 Patch 3' },
];

const sessionStates = {
  ready: {
    enabled: true, state: 'ready', processId: 11872, startedAt: minutesAgo(42),
    busySince: null, currentScript: null, requestsServed: 37, lastError: null,
  },
  busy: {
    enabled: true, state: 'busy', processId: 11872, startedAt: minutesAgo(43),
    busySince: new Date(Date.now() - 4_000).toISOString(), currentScript: 'compile.py',
    requestsServed: 37, queuedRequests: 2, lastError: null,
  },
  stopped: {
    enabled: true, state: 'stopped', processId: null, startedAt: null,
    busySince: null, currentScript: null, requestsServed: 0, lastError: null,
  },
  // Password-protected project that CODESYS could not open yet: the row asks for the password.
  locked: {
    enabled: true, state: 'stopped', processId: null, startedAt: null,
    busySince: null, currentScript: null, requestsServed: 0, lastError: null,
    passwordNeeded: 'password_required', hasPassword: false,
  },
};

// GET /sessions: one status per configured project, default first. With several projects
// they show different states, so the screenshot shows each project's session separately.
const sessionList = (s, state) => {
  const named = (status, p, i) => ({
    ...status, project: p.name, projectPath: p.path,
    processId: status.processId && status.processId + i * 1316,
  });
  const projects = projectList(s);
  const others = [sessionStates.busy, sessionStates.stopped];
  return projects.map((p, i) => named(i === 0 ? sessionStates[state] : others[(i - 1) % others.length], p, i));
};

const pou = (path, type, language) => ({ name: path.split('/').pop(), path, type, language });
const structure = {
  projectPath: PROJECT,
  applications: ['Device/PLC Logic/Application'],
  folders: [
    'Device/PLC Logic/Application/Conveyor',
    'Device/PLC Logic/Application/Types',
  ],
  pous: [
    pou('Device/PLC Logic/Application/PLC_PRG', 'PRG', 'ST'),
    pou('Device/PLC Logic/Application/Conveyor/FB_Conveyor', 'FB', 'ST'),
    pou('Device/PLC Logic/Application/Conveyor/FB_Motor', 'FB', 'ST'),
    pou('Device/PLC Logic/Application/Conveyor/FC_Scale', 'FUN', 'ST'),
    pou('Device/PLC Logic/Application/Conveyor/SFC_Sequence', 'PRG', 'SFC'),
  ],
  gvls: [
    { name: 'GVL_IO', path: 'Device/PLC Logic/Application/GVL_IO', variableCount: 24 },
    { name: 'GVL_Params', path: 'Device/PLC Logic/Application/GVL_Params', variableCount: 9 },
  ],
  duts: [
    { name: 'ST_MotorData', path: 'Device/PLC Logic/Application/Types/ST_MotorData', kind: 'STRUCT' },
  ],
  enums: [
    { name: 'E_ConveyorState', path: 'Device/PLC Logic/Application/Types/E_ConveyorState', valueCount: 5 },
  ],
  counts: { pous: 5, gvls: 2, duts: 1, enums: 1 },
};

const listing = {
  path: PROJECT_DIR,
  parent: 'C:\\Projects',
  entries: [
    { name: 'Backup', fullPath: `${PROJECT_DIR}\\Backup`, isDirectory: true },
    { name: 'Libraries', fullPath: `${PROJECT_DIR}\\Libraries`, isDirectory: true },
    { name: 'Conveyor.project', fullPath: PROJECT, isDirectory: false },
    { name: 'Conveyor_Test.project', fullPath: `${PROJECT_DIR}\\Conveyor_Test.project`, isDirectory: false },
  ],
};

async function newPage(browser, sessionState = 'ready', colorScheme = 'light', current = settings) {
  const page = await browser.newPage({ viewport: { width: 900, height: 900 }, deviceScaleFactor: 2, colorScheme });
  const json = (route, body) => route.fulfill({ contentType: 'application/json', body: JSON.stringify(body) });
  await page.route('**/settings', (r) => json(r, current));
  await page.route('**/profiles?*', (r) => json(r, profiles));
  await page.route('**/projects', (r) => json(r, projectList(current)));
  await page.route('**/sessions', (r) => json(r, sessionList(current, sessionState)));
  await page.route(/\/structure(\?.*)?$/, (r) => json(r, structure));
  await page.route('**/files?*', (r) => json(r, listing));
  await page.goto(BASE_URL + '/');
  await page.waitForSelector('#app-version:not(:empty)');
  await page.waitForSelector('#profile-status.ok');
  const dot = sessionStates[sessionState].passwordNeeded ? 'error' : sessionState;
  await page.waitForSelector('.session-row .session-dot.' + dot);
  return page;
}

const shot = (target, name) => target.screenshot({ path: OUT_DIR + name, animations: 'disabled' });

const executablePath = process.env.CHROMIUM_PATH
  ?? (existsSync('/opt/pw-browsers/chromium') ? '/opt/pw-browsers/chromium' : undefined);
const browser = await chromium.launch({ executablePath });
await mkdir(OUT_DIR, { recursive: true });

try {
  let page = await newPage(browser);
  await shot(page.locator('main'), 'settings-page.png');
  await shot(page.locator('h1'), 'version-badge.png');

  await page.click('#structure-button');
  await page.waitForSelector('#structure-status.ok');
  await shot(page.locator('main'), 'project-structure.png');

  await page.click('.browse-btn[data-target=projectPath]');
  await page.waitForSelector('.modal-entry');
  await page.mouse.move(0, 0);
  await shot(page.locator('.modal'), 'file-browser.png');
  await page.close();

  page = await newPage(browser, 'ready', 'dark');
  await shot(page.locator('main'), 'settings-page-dark.png');
  await page.close();

  for (const state of ['stopped', 'busy']) {
    page = await newPage(browser, state);
    await shot(page.locator('#session-card'), `session-${state}.png`);
    await page.close();
  }
  page = await newPage(browser, 'ready');
  await shot(page.locator('#session-card'), 'session-ready.png');
  await page.close();

  page = await newPage(browser, 'locked');
  await page.waitForSelector('.session-password:not([hidden])');
  await shot(page.locator('#session-card'), 'session-password.png');
  await page.close();

  // Multiple projects: Max projects > 1, additional project rows, session project selector.
  page = await newPage(browser, 'ready', 'light', multiSettings);
  await page.waitForSelector('.session-row:nth-child(3)');
  await shot(page.locator('main'), 'settings-page-multi.png');
  await shot(page.locator('#additional-field'), 'additional-projects.png');
  await shot(page.locator('#session-card'), 'session-multi.png');
  await page.close();

  // Tools tab: the server's own tool list with one tool shown as disabled, and a tool's pop-up.
  // The list is long, so only the top of the card is captured.
  page = await newPage(browser);
  await page.route('**/tools', async (r) => {
    const response = await r.fetch();
    const tools = await response.json();
    await r.fulfill({ response, json: tools.map((t) => ({ ...t, enabled: t.name !== 'boot_application' })) });
  });
  await page.click('#tab-tools');
  await page.waitForSelector('.tool-row');
  await page.click('.tool-info[aria-label="About compile"]');
  await page.mouse.move(0, 0);
  const card = await page.locator('main').boundingBox();
  await page.screenshot({
    path: OUT_DIR + 'tools-tab.png', animations: 'disabled',
    clip: { x: card.x, y: card.y, width: card.width, height: 680 },
  });
  await page.close();

  page = await browser.newPage({ viewport: { width: 1200, height: 1000 }, deviceScaleFactor: 2 });
  await page.goto(BASE_URL + '/swagger/index.html');
  await page.waitForSelector('.opblock');
  await shot(page, 'swagger.png');
  await page.close();
} finally {
  await browser.close();
}

console.log(`Screenshots written to ${OUT_DIR}`);
