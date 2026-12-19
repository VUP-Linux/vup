const { setTimeout: sleep } = require('node:timers/promises');

async function waitForTurn({ github, context, core, pause = sleep }) {
  // Take one snapshot. Later runs have higher numbers and must wait for us.
  // Don't filter by branch: manual builds also write the same release tags.
  const active = await github.paginate(github.rest.actions.listWorkflowRuns, {
    ...context.repo, workflow_id: 'build.yml', per_page: 100, exclude_pull_requests: true,
  }, ({ data }) => data.filter(run => run.status !== 'completed'));

  if (!active.some(run => run.id === context.runId && run.run_number === context.runNumber)) {
    throw new Error('Cannot confirm our position in the Build and Release queue.');
  }

  // Watch only one run at a time. Even if the nearest predecessor failed
  // before publishing, an earlier run might still be building.
  const earlier = active.filter(run => run.run_number < context.runNumber)
    .sort((a, b) => b.run_number - a.run_number);
  for (const run of earlier) {
    core.info(`Waiting for Build and Release #${run.run_number} (${run.html_url})`);
    while (true) {
      const { data } = await github.rest.actions.getWorkflowRun({
        ...context.repo, run_id: run.id,
      });
      if (data.status === 'completed') break;
      await pause(30000);
    }
  }
}

module.exports = { waitForTurn };
