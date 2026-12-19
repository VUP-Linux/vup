const assert = require('node:assert/strict');
const { test } = require('node:test');
const { waitForTurn } = require('./publication.cjs');

function run(number, status = 'in_progress') {
  return { id: 1000 + number, run_number: number, status };
}

function fixture(number, pages) {
  const calls = [];
  const actions = {
    listWorkflowRuns: async () => pages,
    getWorkflowRun: async ({ run_id }) => {
      calls.push(run_id);
      return { data: pages.flat().find(item => item.id === run_id) };
    },
  };
  const github = {
    rest: { actions },
    paginate: async (method, options, map) => {
      assert.equal(options.workflow_id, 'build.yml');
      return (await method(options)).flatMap(data => map({ data }));
    },
  };
  return {
    github, calls, core: { info() {} },
    context: { repo: { owner: 'VUP-Linux', repo: 'vup' }, runId: run(number).id, runNumber: number },
    pause: async () => assert.fail('Unexpected wait'),
  };
}

test('the first build ignores itself, newer builds, and completed failures', async () => {
  const f = fixture(2, [[run(3), run(2), { ...run(1, 'completed'), conclusion: 'failure' }]]);
  await waitForTurn(f);
  assert.deepEqual(f.calls, []);
});

test('three builds finishing in reverse order publish in run order', async () => {
  const runs = [run(1), run(2), run(3)];
  const published = [];
  const waiting = new Map();
  async function publish(number) {
    const f = fixture(number, [[runs[2], runs[1]], [runs[0]]]);
    f.pause = () => new Promise(resolve => waiting.set(number, resolve));
    await waitForTurn(f);
    published.push(number);
    runs[number - 1].status = 'completed';
  }
  const last = publish(3);
  const middle = publish(2);
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(published, []);
  await publish(1);
  waiting.get(2)();
  await middle;
  waiting.get(3)();
  await last;
  assert.deepEqual(published, [1, 2, 3]);
});

test('a cancelled predecessor does not let us pass an older queued run', async () => {
  const first = run(1, 'queued');
  const second = run(2, 'waiting');
  const f = fixture(3, [[run(3), second], [first]]);
  f.pause = async () => {
    if (second.status !== 'completed') {
      second.status = 'completed';
      second.conclusion = 'cancelled';
    } else {
      first.status = 'completed';
    }
  };
  await waitForTurn(f);
  assert.deepEqual(f.calls, [second.id, second.id, first.id, first.id]);
});

test('incomplete or unavailable queue data cannot unlock publication', async () => {
  await assert.rejects(waitForTurn(fixture(2, [[run(1)]])), /Cannot confirm/);
  const f = fixture(2, [[run(2), run(1)]]);
  f.github.rest.actions.getWorkflowRun = async () => { throw new Error('API unavailable'); };
  await assert.rejects(waitForTurn(f), /API unavailable/);
});
