import {Composition, staticFile} from 'remotion';
import {Segment} from './Segment';
import type {ShotSpec} from './Shot';

type SegmentProps = {shots: ShotSpec[]};

export const RemotionRoot = () => (
  <Composition<SegmentProps>
    id="Segment"
    component={Segment}
    fps={24}
    width={1920}
    height={1080}
    durationInFrames={24}
    defaultProps={{shots: []}}
    calculateMetadata={async () => {
      const data = await fetch(staticFile('segment.json')).then((r) => r.json());
      const frames = (data.shots as ShotSpec[]).reduce(
        (acc, s) => acc + Math.max(1, Math.round(s.frames)),
        0
      );
      return {durationInFrames: frames, props: {shots: data.shots as ShotSpec[]}};
    }}
  />
);
