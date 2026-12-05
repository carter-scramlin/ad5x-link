// Explicit opt-in: public provider import and software slicing only, never printing.
import {chromium} from 'playwright';
import {strict as assert} from 'node:assert';
import {readFile, writeFile, mkdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';

if (process.env.AD5X_REAL_SMOKE !== '1') throw Error('Set AD5X_REAL_SMOKE=1 to exercise public providers and Umbrel software slicing.');
const root = new URL('../../../', import.meta.url);
const privateEnv = Object.fromEntries((await readFile(new URL('runtime/dev.env', root), 'utf8')).trim().split('\n').map(line => {
  const separator = line.indexOf('=');
  return [line.slice(0, separator), line.slice(separator + 1)];
}));
assert(privateEnv.AD5X_ADMIN_TOKEN, 'Local app authorization must exist.');
const evidenceDir = new URL('docs/evidence/', root);
await mkdir(evidenceDir, {recursive: true});
const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE});
let page;
try {
  const context = await browser.newContext({viewport: {width: 1440, height: 1000}});
  await context.addInitScript(token => sessionStorage.setItem('ad5x-token', token), privateEnv.AD5X_ADMIN_TOKEN);
  page = await context.newPage();
  const posts = [];
  let slice, project, snapshot;
  page.on('request', request => { if (request.method() === 'POST') posts.push(new URL(request.url()).pathname); });
  page.on('response', async response => {
    if (response.request().method() !== 'POST' || !response.ok()) return;
    const path = new URL(response.url()).pathname;
    if (path.endsWith('/models/import')) project = await response.json();
    if (path.endsWith('/slicing/snapshots')) snapshot = await response.json();
    if (/\/projects\/[^/]+\/slices$/.test(path)) slice = await response.json();
  });
  await page.goto('http://127.0.0.1:18393');
  await page.getByRole('searchbox').fill('benchy');
  await page.getByRole('button', {name: 'Search', exact: true}).click();
  await page.getByRole('button', {name: /^Choose files for /}).first().waitFor({timeout: 45000});
  const counts = await page.locator('.model-card').count();
  assert(counts > 0);
  await page.getByRole('heading', {name: 'Models', exact: true}).scrollIntoViewIfNeeded();
  await page.locator('.model-card img').first().scrollIntoViewIfNeeded();
  await page.waitForFunction(() => {
    const image = document.querySelector('.model-card img');
    return image?.complete && image.naturalWidth > 0;
  }, undefined, {timeout: 15000});
  await page.screenshot({path: new URL('redesign-discover-desktop.png', evidenceDir).pathname});
  await page.setViewportSize({width: 390, height: 844});
  await page.evaluate(() => window.scrollTo(0, document.querySelector('.results-heading').getBoundingClientRect().top + scrollY - 90));
  await page.screenshot({path: new URL('redesign-discover-phone.png', evidenceDir).pathname});
  await page.getByRole('button', {name: /^Choose files for /}).first().click();
  await page.getByRole('radio', {name: /3dbenchy.stl/i}).check({timeout: 30000});
  await page.getByRole('button', {name: 'Import selected file', exact: true}).click();
  await page.getByRole('heading', {name: 'Prepare your print'}).waitFor({timeout: 90000});
  await page.getByRole('button', {name: 'Load engine profiles'}).click();
  await page.getByLabel('Infill (%)').waitFor({timeout: 30000});
  // Choose observed profiles by exact name; these are software profiles, not hardware qualification.
  await page.getByLabel('Printer profile').selectOption({label: 'Flashforge AD5X · Flashforge AD5X'});
  await page.getByLabel(/^Process profile/).selectOption({label: 'Everyday'});
  await page.getByLabel('Filament profile').selectOption({label: 'Flashforge PLA'});
  const slots = page.getByLabel('Engine slot');
  assert.equal(await slots.locator('option').count(), 2, 'Multiple engine slots require explicit operator choice.');
  await slots.selectOption({index: 1});
  const nozzleText = await page.locator('.prepare-settings .note').first().innerText();
  const profileNozzle = /Library nozzle: (\d+(?:\.\d+)?) mm\./.exec(nozzleText)?.[1];
  assert(profileNozzle, 'Read the library nozzle; never infer hardware nozzle.');
  await page.getByLabel('Nozzle diameter (mm)').fill(profileNozzle);
  await page.getByLabel('Layer height (mm)').fill('0.2');
  await page.getByLabel('Infill (%)').fill('37');
  await page.getByLabel('Wall loops').fill('4');
  await page.getByLabel(/^Supports/).selectOption('off');
  await page.getByRole('button', {name: 'Slice model', exact: true}).click();
  await page.getByRole('img', {name: 'Actual linear extrusion toolpaths'}).waitFor({timeout: 180000});
  assert(slice && project && snapshot, 'Submission provenance was not observed.');
  const previewLines = await page.locator('.toolpath svg line').count();
  assert(previewLines > 0);
  await page.getByRole('img', {name: 'Actual linear extrusion toolpaths'}).scrollIntoViewIfNeeded();
  await page.screenshot({path: new URL('redesign-preview-phone.png', evidenceDir).pathname});
  await page.setViewportSize({width: 1440, height: 1000});
  await page.evaluate(() => window.scrollTo(0, 200));
  await page.screenshot({path: new URL('redesign-preview-desktop.png', evidenceDir).pathname});
  const headers = {Authorization: 'Bearer ' + privateEnv.AD5X_ADMIN_TOKEN};
  const api = async path => {
    const response = await context.request.get('http://127.0.0.1:18393/api/v1' + path, {headers});
    assert(response.ok(), 'Readback failed: ' + path);
    return response;
  };
  const state = await (await api('/slices/' + slice.id)).json();
  const artifact = await (await api('/slices/' + slice.id + '/artifact')).body();
  const provenance = await (await api('/projects/' + project.id + '/source')).json();
  assert.equal(state.status, 'completed');
  assert.equal(state.physical_printer_eligible, false);
  assert.equal(createHash('sha256').update(artifact).digest('hex'), state.artifact_sha256);
  const gcode = artifact.toString('utf8');
  const actualSettings = Object.fromEntries(['sparse_infill_density', 'wall_loops', 'enable_support'].map(key => {
    const match = new RegExp('^; ' + key + ' = ([^\\r\\n]+)', 'm').exec(gcode);
    assert(match, 'Generated G-code did not report ' + key);
    return [key, match[1].trim()];
  }));
  assert.deepEqual(actualSettings, {sparse_infill_density: '37%', wall_loops: '4', enable_support: '0'});
  const forbiddenPosts = posts.filter(path => !path.endsWith('/models/import') && !path.endsWith('/slicing/snapshots') && !/\/projects\/[^/]+\/slices$/.test(path));
  assert.deepEqual(forbiddenPosts, []);
  const evidence = {scope: 'Real public search/import and Umbrel software slicing, not physical acceptance',
    source: 'Printables', source_url: 'https://www.printables.com/model/3161', source_file: '3dbenchy.stl',
    project_id: project.id, snapshot_id: snapshot.id, slice_id: slice.id,
    settings: {infill_percent: 37, wall_loops: 4, supports: 'off'}, actual_gcode_settings: actualSettings,
    artifact_bytes: artifact.length, artifact_sha256: state.artifact_sha256,
    rendered_preview_segments: previewLines, provenance, post_paths: posts,
    physical_printer_eligible: false, printer_mutations: 0};
  await writeFile(new URL('redesign-live-workflow.json', evidenceDir), JSON.stringify(evidence, null, 2) + '\n');
  console.log(JSON.stringify(evidence, null, 2));
} catch (error) {
  if (page) {
    console.error((await page.locator('body').innerText()).slice(0, 3000));
    await page.screenshot({path: new URL('runtime/redesign-smoke-error.png', root).pathname});
  }
  throw error;
} finally { await browser.close(); }
