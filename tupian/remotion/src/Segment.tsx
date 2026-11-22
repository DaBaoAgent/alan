import {Sequence, AbsoluteFill} from 'remotion';
import {Shot, type ShotSpec} from './Shot';

export const Segment: React.FC<{shots: ShotSpec[]}> = ({shots}) => {
  let from = 0;
  return (
    <AbsoluteFill style={{backgroundColor: 'black'}}>
      {shots.map((s, i) => {
        const start = from;
        from += Math.max(1, Math.round(s.frames));
        return (
          <Sequence key={s.id} from={start} durationInFrames={Math.max(1, Math.round(s.frames))} name={`${i + 1}_${s.id}`}>
            <Shot spec={s} />
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
