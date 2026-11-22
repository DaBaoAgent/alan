import {AbsoluteFill, Img, interpolate, Easing, staticFile, useCurrentFrame} from 'remotion';

export type Move = 'push_in' | 'pull_out' | 'pan_x' | 'pan_y' | 'roll' | 'handheld' | 'flat';

export type ShotSpec = {
  id: string;
  src: string;
  frames: number;
  move: Move;
  seed?: number;
};

const OVERSCAN = 1.15; // 静帧先放大 15%，留出运镜余量
export const Shot: React.FC<{spec: ShotSpec}> = ({spec}) => {
  const frame = useCurrentFrame();
  const total = Math.max(1, spec.frames);
  const p = interpolate(frame, [0, total - 1], [0, 1], {
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });

  let scale = 1;
  let tx = 0; // %
  let ty = 0; // %
  let rot = 0;

  switch (spec.move) {
    case 'flat':
      // 文字卡专用：零裁切，只留亚像素呼吸，保证文字完整留在画面内
      scale = 1 + 0.002 * p;
      tx = 0.05 * p;
      break;
    case 'push_in':
      scale = 1 + 0.06 * p;
      break;
    case 'pull_out':
      scale = 1.06 - 0.06 * p;
      break;
    case 'pan_x':
      scale = 1.05;
      tx = -2.6 + 5.2 * p;
      break;
    case 'pan_y':
      scale = 1.05;
      ty = -2.0 + 4.0 * p;
      break;
    case 'roll':
      scale = 1.02;
      rot = -0.3 + 0.6 * p;
      break;
    case 'handheld': {
      scale = 1.03 + 0.008 * Math.sin((frame / 24) * Math.PI * 0.7);
      const s = spec.seed ?? 0;
      // 亚像素抖动：0.5px 量级
      tx = (Math.sin(frame * 0.92 + s) * 0.5 + Math.sin(frame * 1.7 + s * 2.3) * 0.3) / 19.2;
      ty = (Math.cos(frame * 0.81 + s) * 0.5 + Math.sin(frame * 1.3 + s) * 0.3) / 10.8;
      break;
    }
  }

  const os = spec.move === 'flat' ? 1.0 : OVERSCAN;

  // 放映机闪烁：两条不通频的正弦叠加，±3.5% 亮度泵动，逐镜相位错开
  const s0 = spec.seed ?? 0;
  const flicker =
    1 + 0.025 * Math.sin(frame * 1.37 + s0) + 0.012 * Math.sin(frame * 4.1 + s0 * 2.1);

  return (
    <AbsoluteFill style={{backgroundColor: 'black', overflow: 'hidden'}}>
      <Img
        src={staticFile(spec.src)}
        style={{
          position: 'absolute',
          width: `${os * 100}%`,
          height: `${os * 100}%`,
          left: `${-(os - 1) * 50}%`,
          top: `${-(os - 1) * 50}%`,
          objectFit: 'cover',
          filter: `brightness(${flicker})`,
          transform: `translate(${tx}%, ${ty}%) scale(${scale}) rotate(${rot}deg)`,
          transformOrigin: 'center center',
        }}
      />
    </AbsoluteFill>
  );
};
