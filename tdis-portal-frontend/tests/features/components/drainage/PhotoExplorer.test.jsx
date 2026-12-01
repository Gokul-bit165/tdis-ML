import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import * as drainageService from '@/services/drainageService';
import PhotoExplorer from '@/components/drainage/PhotoExplorer';

const ring = [
  [0.1, 0.1],
  [0.4, 0.1],
  [0.2, 0.4],
];
const photo = (slug, flight, defects, hasPhoto = true) => ({
  name: `${slug}.JPG`,
  slug,
  flight,
  lat: 29.5,
  lon: -95.2,
  agl: 120,
  yaw: 200,
  pitch: -12,
  h_acc: 0.6,
  source: 'geotags_csv_ppk',
  aspect: 1.5,
  corners: [
    [-95.21, 29.49],
    [-95.19, 29.49],
    [-95.19, 29.51],
    [-95.21, 29.51],
  ],
  has_photo: hasPhoto,
  defects,
});
const photos = [
  photo('A_00001', 'Flight A', [
    { id: 1, c: 'tire', p: [ring] },
    { id: 2, c: 'bank_erosion', p: [ring] },
  ]),
  photo('A_00002', 'Flight A', [{ id: 3, c: 'tire', p: [ring] }], false),
  photo('B_00007', 'Flight B', [{ id: 4, c: 'vegetation_overgrowth', p: [ring] }]),
];
const defectInfo = new Map([
  [1, { category: 'tire', area: 0.5 }],
  [2, { category: 'bank_erosion', area: 12 }],
  [3, { category: 'tire', area: 1 }],
  [4, { category: 'vegetation_overgrowth', area: 4 }],
]);

describe('PhotoExplorer', () => {
  const props = () => ({
    manifest: { version: 'v1' },
    defectInfo,
    target: null,
    onTargetUsed: vi.fn(),
    onShowDefect: vi.fn(),
    onShowPhoto: vi.fn(),
  });

  beforeEach(() => {
    vi.spyOn(drainageService, 'getDrainagePhotoIndex').mockResolvedValue(photos);
  });
  afterEach(() => vi.restoreAllMocks());

  const cards = () => within(screen.getByLabelText('Photo gallery')).getAllByRole('button');

  it('lists every photo with counts and a placeholder for unpublished ones', async () => {
    render(<PhotoExplorer {...props()} />);
    expect(await screen.findByText('3 of 3 · 2 with image')).toBeInTheDocument();
    expect(cards()).toHaveLength(3);
    expect(screen.getByText('Photo not published')).toBeInTheDocument();
    expect(screen.getByText('2 defects')).toBeInTheDocument();
  });

  it('filters by flight, class, search and published images', async () => {
    render(<PhotoExplorer {...props()} />);
    await screen.findByLabelText('Photo gallery');

    fireEvent.change(screen.getByLabelText('Flight'), { target: { value: 'Flight B' } });
    expect(cards()).toHaveLength(1);
    fireEvent.change(screen.getByLabelText('Flight'), { target: { value: '' } });

    // Only tires: photos without a tire drop out.
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }));
    fireEvent.click(screen.getByRole('button', { name: /tires/i, pressed: false }));
    expect(cards()).toHaveLength(2);

    fireEvent.click(screen.getByLabelText('With image only'));
    expect(cards()).toHaveLength(1);

    fireEvent.click(screen.getByRole('button', { name: 'All' }));
    fireEvent.click(screen.getByLabelText('With image only'));
    fireEvent.change(screen.getByLabelText('Search photos'), { target: { value: '00007' } });
    expect(cards()).toHaveLength(1);
    fireEvent.change(screen.getByLabelText('Search photos'), { target: { value: 'nothing' } });
    expect(screen.getByText('No photos match these filters.')).toBeInTheDocument();
  });

  it('opens a photo, selects a defect and links to the map', async () => {
    const p = props();
    render(<PhotoExplorer {...p} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Open photo A_00001.JPG' }));
    const viewer = screen.getByRole('dialog', { name: 'Photo A_00001.JPG' });
    expect(viewer).toHaveTextContent('Defects in this photo (2)');
    expect(viewer).toHaveTextContent('S 200°');

    fireEvent.click(within(viewer).getByRole('button', { name: '#2 · 12.00 m²' }));
    fireEvent.click(within(viewer).getByRole('button', { name: 'Show defect #2 on map' }));
    expect(p.onShowDefect).toHaveBeenCalledWith(2);

    fireEvent.click(within(viewer).getByRole('button', { name: /show photo area on map/i }));
    expect(p.onShowPhoto).toHaveBeenCalledWith(expect.objectContaining({ slug: 'A_00001' }));

    // Next photo with the arrow key, back to the gallery with Escape.
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(screen.getByRole('dialog', { name: 'Photo A_00002.JPG' })).toHaveTextContent(
      'Photo not published yet'
    );
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('opens the photo it was sent to from the map', async () => {
    const p = props();
    render(<PhotoExplorer {...p} target={{ slug: 'B_00007', defectId: 4 }} />);
    expect(await screen.findByRole('dialog', { name: 'Photo B_00007.JPG' })).toBeInTheDocument();
    expect(p.onTargetUsed).toHaveBeenCalled();
  });
});
