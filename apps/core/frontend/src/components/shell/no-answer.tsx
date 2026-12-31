/** What stands in an app's place while it doesn't answer, by its title. It says that nobody has to press anything. */

import { Unplug } from 'lucide-react';

export function NoAnswer({ title }: { title: string }) {
  return (
    <div className="no-answer" role="status" data-testid="shell.no-answer">
      <Unplug className="icon" aria-hidden="true" />
      <h2>{title} doesn&rsquo;t answer</h2>
      <p>Pilot tries again until it does.</p>
    </div>
  );
}
