import sys

from yard_tui.runner import Jobs


async def test_a_job_keeps_its_command_output_and_exit(tmp_path):
    seen = []
    jobs = Jobs(on_change=seen.append)
    job = await jobs.run("say", [sys.executable, "-c", "print('one'); print('two'); raise SystemExit(4)"], tmp_path)
    assert job.output[0].startswith("$ ")
    assert job.output[1:3] == ["one", "two"]
    assert job.exit_code == 4 and job.state == "exit 4"
    assert seen and jobs.running == []


async def test_a_command_that_cannot_start_is_a_failed_job(tmp_path):
    job = await Jobs().run("nothing", ["no-such-tool-yard-tui"], tmp_path)
    assert job.exit_code == 127
    assert "could not start" in job.output[-1]


async def test_a_stopped_job_says_stopped_and_its_children_end(tmp_path):
    import asyncio

    jobs = Jobs()
    task = asyncio.create_task(jobs.run("wait", ["sh", "-c", "sleep 30 & wait"], tmp_path))
    while not jobs.all or jobs.all[0]._proc is None:
        await asyncio.sleep(0.01)
    job = jobs.all[0]
    assert job.stop() is True
    await asyncio.wait_for(task, 5)
    assert job.state == "stopped"
    assert job.stop() is False


async def test_a_line_longer_than_the_stream_limit_is_kept_and_the_job_goes_on(tmp_path):
    script = "import sys; sys.stdout.write('x' * 200000 + '\\n'); print('after'); sys.stdout.write('tail')"
    job = await Jobs().run("long", [sys.executable, "-c", script], tmp_path)
    assert job.exit_code == 0
    assert job.output[1] == "x" * 200000
    assert job.output[2:4] == ["after", "tail"]
