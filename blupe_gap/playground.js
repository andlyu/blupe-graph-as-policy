/* Integration hooks for the pinned BluPe browser runner. */
window.yamApplication = {
  showPendingRobots: false,

  sessionReady(session, { $, api, providerChanged }) {
    const choice = $('provider').querySelector('[value="graph_as_policy"]');
    if (!choice) return;
    $('provider').replaceChildren(choice);
    $('provider').value = choice.value;
    this.cameraRun = session.read_only === true && session.gap_camera_run === true;
    $('runForm').dataset.cameraRun = String(this.cameraRun);
    $('email').required = true;
    if (this.cameraRun) $('email').required = false;
    document.querySelector('label[for="email"]').textContent = 'Email';
    $('emailHelp').textContent = 'Used for the robot queue. Your email is kept out of public run details.';
    $('runnerIdentity').querySelector('.help').textContent = 'Your name will appear with your public run.';
    const status = $('gapCameraStatus');
    status.hidden = !this.cameraRun;
    if (this.cameraRun) {
      $('localRunTitle').textContent = 'Run Graph-as-Policy';
      $('runnerIdentity').querySelector('.help').textContent =
        'Your name is public with this camera run. No arm movement or queue entry.';
      $('emailHelp').textContent = 'Optional. Your email stays in this browser for camera runs.';
      document.querySelector('label[for="email"]').textContent = 'Email (optional)';
      status.textContent = 'Live camera only · Run checks the marker and keyboard. This mode cannot move the arms.';
    }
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
    const scene = $('gapScene');
    scene.hidden = !session.gap_scene_check;
    if (scene.hidden) return;
    const button = $('gapCheckScene');
    const result = $('gapSceneResult');
    button.onclick = async () => {
      button.disabled = true;
      result.dataset.warn = 'false';
      result.textContent = 'Reading color and depth from the top camera. This check sends no motion.';
      try {
        const check = await api('/api/marker-scene', {});
        const time = new Date(check.captured_at * 1000).toLocaleTimeString();
        result.dataset.warn = String(check.reach_check.reason !== 'missing_grasp');
        result.textContent = `${time} · Pen and keyboard found. ${check.reach_check.detail} Camera estimate only.`;
      } catch (error) {
        result.dataset.warn = 'true';
        result.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    };
  },

  async runCamera({ $, api }) {
    const status = $('gapCameraStatus');
    const button = $('gapCheckScene');
    button.disabled = true;
    status.textContent = 'Running Graph-as-Policy · Reading color and depth from the top camera…';
    try {
      const run = await api('/api/marker-run', {runner_name: $('runnerName').value.trim()});
      const step = run.stop.node === 'capture_initial' ? 'camera capture' : 'grasp check';
      status.textContent = `${run.model} · ${run.runner_name} · Camera only · Stopped at ${step}. ${run.stop.detail} No arm movement. `;
      const link = document.createElement('a');
      link.href = '/api/marker-runs/' + encodeURIComponent(run.run_id);
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = 'View run details';
      status.append(link);
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  },

  runLabel() { return 'Run Graph-as-Policy'; },

  observeRunTiming(state, $) {
    const evidence = $('gapRunTiming');
    const list = $('gapRunTimingItems');
    const interactions = state.interactions?.events || [];
    const events = state.run_summary?.events || [];
    const recorder = $('gapRecorderStatus');
    const replay = state.attempt_id && !this.cameraRun && [...interactions].reverse().find(event =>
      ['replay_capture', 'replay_encoding', 'replay_ready', 'replay_failed'].includes(event.kind) &&
      (!event.details?.episode_id || event.details.episode_id === state.episode_id));
    let recording = '';
    if (replay?.kind === 'replay_capture') recording = 'Recording the overhead camera for replay.';
    if (replay?.kind === 'replay_encoding') recording = 'Capture finished. Preparing the video for playback.';
    if (replay?.kind === 'replay_ready') recording = replay.details?.partial
      ? 'Replay ready with gaps in camera coverage. Open past runs to review it.'
      : 'Replay ready. Open past runs to review it.';
    if (replay?.kind === 'replay_failed') recording =
      'Recording or playback preparation failed. Check the camera and recorder, then look in past runs for a recovered clip.';
    if (recorder.textContent !== recording) recorder.textContent = recording;
    recorder.hidden = !recording;
    const launch = interactions.find(event => event.kind === 'gap_run_submission')?.details;
    const home = interactions.find(event => event.kind === 'gap_progress' &&
      event.details?.stage === 'home_feedback_confirmed')?.details;
    const queue = events.find(event => event.type === 'queue_entry');
    const admission = events.find(event => event.type === 'lifecycle' &&
      event.state === 'preparing' && event.reason === 'jetson_leased');
    const rows = state.attempt_id ? [
      ['Run form submitted (browser UTC)', launch?.browser_submitted_at],
      ['Run launch started (server UTC)', launch?.server_received_at],
      ['Workflow and calibration checked (server UTC)', launch?.workflow_ready_at],
      ['Queue entry (BluPe UTC)', queue?.timestamp],
      ['Queue admission (BluPe UTC)', admission?.timestamp],
      ['Settled Home feedback (station UTC)', home?.observed_at],
    ].filter(([, timestamp]) => Number.isFinite(timestamp) && timestamp > 0 && timestamp < 253402300800) : [];
    const labels = rows.map(([label, timestamp]) => `${label} · ${new Date(timestamp * 1000).toISOString()}`);
    if (list.dataset.signature !== labels.join('\n')) {
      list.replaceChildren(...labels.map(label => Object.assign(document.createElement('li'), {textContent: label})));
      list.dataset.signature = labels.join('\n');
    }
    evidence.hidden = !labels.length;
  },

  inlineRunStage(state) {
    if (state?.provider?.provider !== 'graph_as_policy') return '';
    if (state.status === 'queued') return 'Waiting for robot admission. The queue will grant a turn when the station is ready.';
    const stage = state.provider.graph_stage;
    if (state.status === 'running' && stage === 'waiting_for_home')
      return 'Queue admission complete. Waiting for the arms to reach Home and settle.';
    if (state.status === 'running' && stage === 'executing_workflow')
      return 'Startup complete. Graph-as-Policy is evaluating the next workflow step.';
    if (state.status === 'running' && stage === 'capturing_observation')
      return 'Graph-as-Policy is reading a fresh overhead RGB-D frame.';
    if (state.status === 'running' && stage === 'perceiving_object')
      return 'Graph-as-Policy is locating the requested object in the overhead view.';
    if (state.status === 'running' && stage === 'waiting_for_motion')
      return 'Graph-as-Policy is waiting for the robot to finish the current movement.';
    if (state.status === 'running' && stage === 'local_validation')
      return 'The runner rejected a command before submission.';
    if (stage === 'graph_complete' && !state.error)
      return 'Graph execution finished.';
    return '';
  },
};
