/* Integration hooks for the pinned BluPe browser runner. */
window.yamApplication = {
  showPendingRobots: false,

  sessionReady(session, { $, providerChanged }) {
    const choice = $('provider').querySelector('[value="graph_as_policy"]');
    if (!choice) return;
    $('provider').replaceChildren(choice);
    $('provider').value = choice.value;
    $('email').required = true;
    document.querySelector('label[for="email"]').textContent = 'Email';
    $('emailHelp').textContent = 'Used for the robot queue. Your email is kept out of public run details.';
    $('runnerIdentity').querySelector('.help').textContent = 'Your name will appear with your public run.';
    $('emailRunVideo').checked = false;
    $('emailRunVideo').closest('.runVideoEmailSetting').hidden = true;
    for (const id of ['openSubscriptionInstructions', 'openCodexInstructions']) $(id).hidden = true;
    const explore = $('meetingExplore');
    if (explore && explore.getAttribute('aria-controls') !== 'pastRunsTable') {
      explore.setAttribute('aria-controls', 'pastRunsTable');
      explore.addEventListener('click', event => {
        event.stopImmediatePropagation();
        $('pastRunsTable').scrollIntoView({block: 'start'});
      }, {capture: true});
    }
    document.title = 'Graph-as-Policy · BluPe';
    providerChanged(false);
  },

  runLabel() { return 'Run Graph-as-Policy'; },

  inlineRunStage(state) {
    if (state?.provider?.provider !== 'graph_as_policy') return '';
    if (state.status === 'queued') return 'Waiting for robot admission. The queue will grant a turn when the station is ready.';
    const stage = state.provider.graph_stage;
    if (state.status === 'running' && stage === 'waiting_for_home')
      return 'Queue admission complete. Waiting for the arms to reach Home and settle.';
    if (state.status === 'running' && stage === 'executing_workflow')
      return 'Startup complete. Graph-as-Policy is evaluating the next workflow step.';
    if (state.status === 'running' && stage === 'waiting_for_motion')
      return 'Graph-as-Policy is waiting for the robot to finish the current movement.';
    if (state.status === 'running' && stage === 'local_validation')
      return 'The runner rejected a command before submission.';
    if (stage === 'graph_complete' && !state.error)
      return 'Graph execution finished. Replay is available from run history when processing finishes.';
    return '';
  },
};
