/**
 * The harbour's logs that the tiny app's page follows, as an app's page does with what it shows: it listens to a log's
 * channel, reads the log once Core has that, goes on by the events, and reads again each time the stream is back.
 */

import { useEffect, useState, useSyncExternalStore } from 'react';
import type { Frame } from 'pilot-core-frame';

type Listens = Pick<Frame, 'listen' | 'stream' | 'timed'>;

const channelOf = (name: string) => `harbour/${name}/log`;

/** How far an event says that a log goes by now. */
const upTo = (data: unknown) => (data as { up_to: number }).up_to;

/** How long the log is, and how many events of it this part of the page heard. */
function Log({ name, frame: { listen, stream, timed }, onStop }: { name: string; frame: Listens; onStop: () => void }) {
  const [lines, setLines] = useState<number | null>(null);
  const [heard, setHeard] = useState(0);
  useEffect(() => {
    // A read can come behind an event that is newer.
    const goesTo = (count: number) => setLines((lines) => Math.max(lines ?? 0, count));
    const read = async () => {
      const answer = await timed(fetch(`/api/harbour/ui/logs/${name}`));
      goesTo(((await answer.json()) as { lines: number }).lines);
    };
    const { ready, stop } = listen(channelOf(name), ({ data }) => {
      goesTo(upTo(data));
      setHeard((heard) => heard + 1);
    });
    void ready.then(read);
    const back = stream.onChange(() => {
      if (stream.read()) void read();
    });
    return () => {
      back();
      stop();
    };
  }, [name, listen, stream, timed]);
  return (
    <li data-testid={`tiny.log.${name}`}>
      {lines === null ? 'not read yet' : `${lines} lines, ${heard} heard`}{' '}
      <button type="button" onClick={onStop}>
        Stop
      </button>
    </li>
  );
}

const MANY = 400;

/** So many logs' channels at once, whose names are too long together for one address. */
function ManyLogs({ name, frame: { listen } }: { name: string; frame: Listens }) {
  const [ready, setReady] = useState(0);
  const [heard, setHeard] = useState<string[]>([]);
  useEffect(() => {
    const all = Array.from({ length: MANY }, (_, berth) => {
      const each = listen(channelOf(`${name}-at-berth-${berth}`), ({ data }) => setHeard((heard) => [...heard, `${berth} to ${upTo(data)}`]));
      void each.ready.then(() => setReady((ready) => ready + 1));
      return each;
    });
    return () => all.forEach(({ stop }) => stop());
  }, [name, listen]);
  return (
    <li data-testid={`tiny.many.${name}`}>
      {ready} ready, heard {heard.join(', ') || 'nothing'}
    </li>
  );
}

export function Logs({ frame }: { frame: Listens }) {
  const { stream, timed } = frame;
  const stands = useSyncExternalStore(stream.onChange, stream.read);
  const [name, setName] = useState('');
  const [parts, setParts] = useState<{ part: number; name: string; many: boolean }[]>([]);
  const follow = (many: boolean) => setParts([...parts, { part: (parts.at(-1)?.part ?? 0) + 1, name, many }]);
  return (
    <section>
      <p data-testid="tiny.stream">{stands ? 'the stream stands' : 'no stream'}</p>
      <label>
        Log
        <input className="field" value={name} onChange={({ target }) => setName(target.value)} data-testid="tiny.log-name" />
      </label>
      <button type="button" onClick={() => follow(false)}>
        Follow
      </button>
      <button type="button" onClick={() => follow(true)}>
        Follow {MANY}
      </button>
      <button type="button" onClick={() => void timed(new Promise(() => {}))}>
        Ask what nobody answers
      </button>
      <ul>
        {parts.map(({ part, name, many }) =>
          many ? (
            <ManyLogs key={part} name={name} frame={frame} />
          ) : (
            <Log key={part} name={name} frame={frame} onStop={() => setParts((parts) => parts.filter((each) => each.part !== part))} />
          ),
        )}
      </ul>
    </section>
  );
}
