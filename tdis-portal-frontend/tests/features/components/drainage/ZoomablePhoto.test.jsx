import React from 'react';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import ZoomablePhoto from '@/components/drainage/ZoomablePhoto';

const manifest = { version: 'v1' };
const photo = {
  slug: 'F1_00007',
  name: 'F1_00007.JPG',
  aspect: 1.5,
  has_photo: true,
  tiles: {
    size: 512,
    levels: [
      [6000, 4000],
      [3000, 2000],
    ],
  },
};

// jsdom has no layout: give every element a 900 x 600 box.
const sizes = {};
beforeAll(() => {
  for (const [prop, value] of [
    ['clientWidth', 900],
    ['clientHeight', 600],
  ]) {
    sizes[prop] = Object.getOwnPropertyDescriptor(HTMLElement.prototype, prop);
    Object.defineProperty(HTMLElement.prototype, prop, { configurable: true, get: () => value });
  }
});
afterAll(() => {
  // The real getters live on Element.prototype; drop the overrides.
  Object.entries(sizes).forEach(([prop, d]) =>
    d ? Object.defineProperty(HTMLElement.prototype, prop, d) : delete HTMLElement.prototype[prop]
  );
});

const setup = (props = {}) => {
  const onSelect = vi.fn();
  render(
    <ZoomablePhoto
      manifest={manifest}
      photo={photo}
      overlay={
        <button type="button" onClick={onSelect}>
          outline
        </button>
      }
      {...props}
    />
  );
  fireEvent.load(screen.getByAltText('Drone photo F1_00007.JPG'));
  return {
    onSelect,
    stage: screen.getByTestId('zoom-stage'),
    world: screen.getByTestId('zoom-world'),
  };
};

describe('ZoomablePhoto', () => {
  it('starts fitted with the base image only', () => {
    const { world } = setup();
    expect(world.style.width).toBe('900px');
    expect(screen.queryAllByTestId('zoom-tile')).toHaveLength(0);
    expect(screen.getByLabelText('Zoom level')).toHaveTextContent('1.0×');
    expect(screen.getByRole('button', { name: 'Zoom out' })).toBeDisabled();
  });

  it('loads sharper tiles for the visible part when zoomed in', () => {
    const { world } = setup();
    fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }));
    fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }));
    expect(parseFloat(world.style.width)).toBeCloseTo(900 * 1.6 * 1.6);
    const tiles = screen.getAllByTestId('zoom-tile');
    expect(tiles.length).toBeGreaterThan(0);
    expect(tiles.length).toBeLessThan(24); // only what is on screen, not all 24 half-resolution tiles
    expect(tiles[0].getAttribute('src')).toMatch(/\/photos\/F1_00007\/1\/\d+_\d+\.jpg\?v=v1$/);
    expect(screen.getByText('1/2 resolution')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Fit photo' }));
    expect(world.style.width).toBe('900px');
  });

  it('zooms with the wheel and pans by dragging without selecting', () => {
    const { stage, world, onSelect } = setup();
    act(() => {
      stage.dispatchEvent(
        new WheelEvent('wheel', {
          deltaY: -600,
          clientX: 450,
          clientY: 300,
          bubbles: true,
          cancelable: true,
        })
      );
    });
    const zoomedWidth = parseFloat(world.style.width);
    expect(zoomedWidth).toBeGreaterThan(900);

    const left = parseFloat(world.style.left);
    fireEvent.pointerDown(stage, { button: 0, clientX: 400, clientY: 300, pointerId: 1 });
    fireEvent.pointerMove(stage, { clientX: 460, clientY: 300, pointerId: 1 });
    fireEvent.pointerUp(stage, { pointerId: 1 });
    expect(parseFloat(world.style.left)).toBeCloseTo(left + 60);
    // The click that ends a drag does not reach the outline...
    fireEvent.click(screen.getByText('outline'));
    expect(onSelect).not.toHaveBeenCalled();
    // ...but a plain click does.
    fireEvent.click(screen.getByText('outline'));
    expect(onSelect).toHaveBeenCalledTimes(1);
  });

  it('zooms to a requested defect box', () => {
    render(<ZoomablePhoto manifest={manifest} photo={photo} focusBox={[0.45, 0.45, 0.55, 0.55]} />);
    expect(parseFloat(screen.getByTestId('zoom-world').style.width)).toBeCloseTo(5000);
  });

  it('shows a placeholder when the photo is not published', () => {
    render(<ZoomablePhoto manifest={manifest} photo={{ ...photo, has_photo: false }} />);
    expect(screen.getByText(/Photo not published yet/)).toBeInTheDocument();
  });
});
