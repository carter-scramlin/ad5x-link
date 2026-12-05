import {cleanup, render, screen, waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach, expect, it, vi} from 'vitest';
import Slicing from './Slicing';

const profiles = {engine: {}, library: {document: {schema: 14, revision: 1,
  printers: [{id: 'ad5x', name: 'My engine profile', model: 'Flashforge AD5X', nozzles: [{diameter: 0.4}], slots: [{id: 'engine-slot', filament: 'pla'}]}],
  processes: [{id: 'everyday', name: 'Everyday'}], filaments: [{id: 'pla', name: 'PLA'}]}}};
afterEach(() => {cleanup(); vi.unstubAllGlobals();});

it('presents a focused preparation workspace instead of an engine debug panel', () => {
  render(<Slicing token="" project={null}/>);
  expect(screen.getByRole('heading', {name: 'Prepare your print'})).toBeInTheDocument();
  expect(screen.getByText('Sliced on your Umbrel')).toBeInTheDocument();
  expect(screen.getByText('Your toolpath appears here')).toBeInTheDocument();
  expect(screen.getByText('Choose a model from Discover or import your own file.')).toBeInTheDocument();
});

it('sends in-app strength and support choices in the immutable slice snapshot', async () => {
  let snapshotBody: unknown;
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    const path = String(url);
    const data = path.endsWith('/profiles') ? profiles
      : path.endsWith('/settings') ? {available: true, fields: ['infill_percent', 'wall_loops', 'supports']}
      : path.endsWith('/snapshots') ? (snapshotBody = JSON.parse(options.body), {id: 'a'.repeat(64)})
      : {id: 'slice-id', status: 'failed'};
    return new Response(JSON.stringify(data));
  }));
  const user = userEvent.setup();
  render(<Slicing token="test" project={{id: 'original', filename: 'model.stl', kind: 'stl'}}/>);
  await user.click(screen.getByRole('button', {name: 'Load engine profiles'}));
  for (const [label, value] of [['Printer profile', 'ad5x'], ['Process profile', 'everyday'], ['Engine slot', 'engine-slot'], ['Filament profile', 'pla']]) {
    await user.selectOptions(await screen.findByLabelText(label), value);
  }
  await user.type(screen.getByLabelText('Nozzle diameter (mm)'), '0.4');
  await user.type(screen.getByLabelText('Layer height (mm)'), '0.2');
  await user.type(screen.getByLabelText('Infill (%)'), '37');
  await user.type(screen.getByLabelText('Wall loops'), '4');
  await user.selectOptions(screen.getByLabelText('Supports'), 'on');
  await user.click(screen.getByRole('button', {name: 'Slice model'}));
  await waitFor(() => expect(snapshotBody).toMatchObject({settings: {infill_percent: 37, wall_loops: 4, supports: 'on'}}));
});

it('captures immutable settings and submits one slice from the primary action', async () => {
  const calls: {path: string; body?: BodyInit | null}[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    const path = String(url); calls.push({path, body: options?.body});
    const data = path.endsWith('/profiles') ? profiles
      : path.endsWith('/snapshots') ? {id: 'a'.repeat(64)}
      : {id: 'slice-id', status: 'failed', error_code: 'fixture_terminal'};
    return new Response(JSON.stringify(data));
  }));
  const user = userEvent.setup();
  render(<Slicing token="test" project={{id: 'original', filename: 'model.stl', kind: 'stl'}}/>);
  await user.click(screen.getByRole('button', {name: 'Load engine profiles'}));
  for (const [label, value] of [['Printer profile', 'ad5x'], ['Process profile', 'everyday'], ['Engine slot', 'engine-slot'], ['Filament profile', 'pla']]) {
    await user.selectOptions(await screen.findByLabelText(label), value);
  }
  await user.type(screen.getByLabelText('Nozzle diameter (mm)'), '0.4');
  await user.type(screen.getByLabelText('Layer height (mm)'), '0.2');
  // Users should not have to operate an internal snapshot button before slicing.
  expect(screen.getByRole('button', {name: 'Slice model'})).toBeEnabled();
  await user.click(screen.getByRole('button', {name: 'Slice model'}));
  await waitFor(() => expect(calls.filter(call => call.path.endsWith('/original/slices'))).toHaveLength(1));
  const relevant = calls.filter(call => call.path.endsWith('/snapshots') || call.path.endsWith('/original/slices'));
  expect(relevant.map(call => call.path)).toEqual(['/api/v1/slicing/snapshots', '/api/v1/projects/original/slices']);
  expect(JSON.parse(relevant[0].body as string)).toEqual({selection: {printer: 'ad5x', print: 'everyday', filaments: ['pla'], slots: ['engine-slot'], layerHeight: 0.2}, nozzle: 0.4});
  expect(JSON.parse(relevant[1].body as string)).toEqual({snapshot_id: 'a'.repeat(64)});
});
