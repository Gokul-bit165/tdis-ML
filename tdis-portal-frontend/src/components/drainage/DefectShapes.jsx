/**
 * @fileoverview AI defect outlines drawn over a drone photo (or a crop of one).
 * Shapes are rings of [x, y] in 0..1 image coordinates, so the SVG scales with the image.
 */

import React from 'react';
import PropTypes from 'prop-types';
import { getDrainageClass } from '../../config/drainageConfig';

const points = (ring) => ring.map(([x, y]) => `${x},${y}`).join(' ');

const DefectShapes = ({
  shapes,
  highlightId = null,
  hoverId = null,
  onSelect,
  onHover,
  dimOthers = false,
}) => (
  <svg
    viewBox="0 0 1 1"
    preserveAspectRatio="none"
    className="pointer-events-none absolute inset-0 h-full w-full overflow-hidden"
    data-testid="defect-shapes"
  >
    {shapes.map((s) => {
      const cls = getDrainageClass(s.c);
      const active = s.id === highlightId || s.id === hoverId;
      const faded = dimOthers && highlightId != null && !active;
      return (
        <g
          key={s.id}
          data-defect-id={s.id}
          className="transition-opacity duration-200"
          style={{
            opacity: faded ? 0.35 : 1,
            cursor: onSelect ? 'pointer' : undefined,
            pointerEvents: onSelect ? 'visiblePainted' : 'none',
          }}
          onClick={onSelect ? (e) => (e.stopPropagation(), onSelect(s.id)) : undefined}
          onMouseEnter={onHover ? () => onHover(s.id) : undefined}
          onMouseLeave={onHover ? () => onHover(null) : undefined}
        >
          {s.p.map((ring, i) => (
            <React.Fragment key={i}>
              {/* White halo under the class colour keeps outlines readable on any background. */}
              <polygon
                points={points(ring)}
                fill="none"
                stroke="#ffffff"
                strokeOpacity={active ? 0.95 : 0.55}
                strokeWidth={active ? 5 : 3}
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
              <polygon
                points={points(ring)}
                fill={cls.color}
                fillOpacity={active ? 0.4 : 0.16}
                stroke={cls.color}
                strokeWidth={active ? 2.5 : 1.75}
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
            </React.Fragment>
          ))}
        </g>
      );
    })}
  </svg>
);

DefectShapes.propTypes = {
  shapes: PropTypes.arrayOf(
    PropTypes.shape({
      id: PropTypes.oneOfType([PropTypes.number, PropTypes.string]).isRequired,
      c: PropTypes.string,
      p: PropTypes.array.isRequired,
    })
  ).isRequired,
  highlightId: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
  hoverId: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
  onSelect: PropTypes.func,
  onHover: PropTypes.func,
  dimOthers: PropTypes.bool,
};

export default DefectShapes;
