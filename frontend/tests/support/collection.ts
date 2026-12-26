/**
 * What a collector gives Pilot, as a spec drives it: an invented scenario's conversations, each
 * published whole, with what Pilot holds of those it ran on the projects the spec gives
 * (POST /api/testing/scenarios, F122.6), a second load replacing the first; and a walk's end
 * (POST /api/testing/walks, F152.14), which sends every person's connections `collection_changed`
 * where a transcript was published since the walk before, a load's among them.
 *
 * Four scenarios. `supper` is the invented story, and `tally`, all of it Pilot's, has the figures the
 * dashboard's specs assert (`TALLY`); the last moment of each is now. `weeks`, all of it Pilot's too, is
 * the last four quota weeks that are over, for a view over time: its load takes some three seconds, and
 * `backend/tests/dashboard/test_weeks.py` pins its figures. `long` is one conversation by hand of 1,136
 * Calls with their texts, for a measure, and no spec of the suite's loads it. The Turns by a person are
 * Ada's and Ben's, whom the seed holds.
 *
 * The kinds of work a load declares stay in the worker's record. `supper` alone declares a second, the leg
 * inside the errand, and an errand opens its legs from then on, where the dashboard's specs have it open its
 * conversations (`scope.spec.ts`, `focus.spec.ts`). A run takes the files in their order, so a spec that
 * loads `supper` stands after `tests/dashboard/`, and none of those there loads it.
 *
 * The collector that serves a conversation's reading is the worker backend's own fake, under
 * /api/testing/collector (`backend-env-extensions.ts`), driven by its verbs: a transcript gone from its
 * home, one that goes on with a long line, past what comes in one answer as well (F154.7), and every read
 * refused, which the fixture takes back after a spec that refused them.
 */

import { expect, type Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';

type ScenarioLoad = components['schemas']['InventedScenarioCreateSchema.6d6b324'];
type Scenario = components['schemas']['InventedScenarioSchema.6d6b324'];
type Walk = components['schemas']['InventedWalkSchema.6d6b324'];

/**
 * The tally's figures over all time on the two projects it is loaded on, as the dashboard's rows
 * answer them (`backend/tests/dashboard/test_tally.py` pins them). Its 16 Calls and 5 Turns of
 * Pilot's span the 4,040 s before its load.
 */
export const TALLY = {
  cost: 2.285275,
  calls: 16,
  turns: 5,
  /** Its `bike-log`'s cost, Calls and Turns: the job. */
  bikeLog: [1.178595, 3, 1],
  /** Its `recipe-box`'s: the work item's run and the chat. */
  recipeBox: [1.10668, 13, 4],
} as const;

export class Collection {
  private refusing = false;

  constructor(
    private readonly page: Page,
    private readonly backendUrl: string,
  ) {}

  /**
   * The scenario loaded, `projects` the project that stands for each of its projects Pilot ran a session
   * on, by the scenario's name of it: `recipe-box` for `supper`, `recipe-box` and `bike-log` for `tally`
   * and `weeks`, none for `long`. Answers its transcripts in the scenario's order, each with its id in the
   * record, by which the reader opens it, and the adopted project that adopted it; `supper`'s group's is
   * made by the stage's service user, which the record has to hold.
   */
  async loadScenario(scenario: ScenarioLoad['scenario'], projects: ScenarioLoad['projects']): Promise<Scenario['transcripts']> {
    const response = await this.page.request.post(`${this.backendUrl}/api/testing/scenarios`, { data: { scenario, projects } });
    expect(response.status(), await response.text()).toBe(201);
    return ((await response.json()) as Scenario).transcripts;
  }

  /** A walk's end, as a collector tells it; answers whether its event was sent. */
  async walk(): Promise<Walk> {
    const response = await this.page.request.post(`${this.backendUrl}/api/testing/walks`);
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json()) as Walk;
  }

  /** The collector's home holds the transcript no more. */
  async gone({ session_id, agent_id }: Scenario['transcripts'][number]): Promise<void> {
    await this.verb('gone', { session_id, agent_id });
  }

  /** The collector refuses every read of a conversation from now on, as one that serves another version of the reading; false, it answers again. */
  async refuse(refuses = true): Promise<void> {
    await this.verb('refuse', { refusal: refuses ? 'version' : null });
    this.refusing = refuses;
  }

  /** The collector answers again after a spec that had it refuse. */
  async restore(): Promise<void> {
    if (this.refusing) await this.refuse(false);
  }

  /** The transcript goes on, after its last call, with a person's line of `characters` characters. */
  async goesOn({ session_id, agent_id }: Scenario['transcripts'][number], characters: number): Promise<void> {
    await this.verb('too-large', { session_id, agent_id, characters });
  }

  /** A verb of the fake collector's. */
  private async verb(verb: string, data: Record<string, unknown>): Promise<void> {
    const response = await this.page.request.post(`${this.backendUrl}/api/testing/collector/fake/${verb}`, { data });
    expect(response.status(), await response.text()).toBe(204);
  }
}
