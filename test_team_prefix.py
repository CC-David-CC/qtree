import unittest
import uuid
from unittest.mock import AsyncMock, patch

import team_engine as engine
import team_prefix as proof


class PrefixTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.gpu, self.cpu = "qwen4-a-gpu", "qwen4-b-cpu"
        self.parent, self.prep, self.anchor = (str(uuid.uuid4()) for _ in range(3))
        self.move = proof.move_id(self.prep)
        self.ready = dict(
            mode="prepare",
            prefix="a" * 64,
            shared=13,
            question=0,
            base=300,
            destination=self.cpu,
            sha="b" * 64,
            size=25,
            full=1024,
        )
        self.used = dict(
            mode="question",
            prefix="a" * 64,
            shared=13,
            question=4,
            base=300,
            move=self.move,
        )
        self.row = dict(
            receipt_hash="f" * 64,
            slot="reader",
            resident=0,
            local_disk=300,
            host_ram=0,
            evaluated=13,
            accepted=0,
            side_proof=self.ready,
        )
        self.delta = dict(
            job=self.move,
            kind="delta",
            state="submitted",
            target=self.cpu,
            source=self.gpu,
            anchor=self.anchor,
            parent=self.parent,
            limit=512,
            preparation=self.prep,
            prefix="a" * 64,
            size=25,
            full=1024,
            tokens=313,
        )
        self.receipt = dict(
            job=self.move,
            turn=self.anchor,
            thread=self.parent,
            preparation=self.prep,
            prefix="a" * 64,
            payload_bytes=25,
            full_bytes=1024,
            target=self.cpu,
            source=self.gpu,
            tokens=313,
            transfer_cc=1,
            charged_cc=1,
            status="posted",
        )

    def test_enabled_route_only(self):
        groups = {self.cpu: dict(prefix_sources=[self.gpu])}
        self.assertEqual(proof.source(groups, [self.cpu], None, False, True), self.gpu)
        for workers, gpu, warm, copies in (
            ([self.cpu], self.gpu, True, True),
            ([self.cpu], self.gpu, False, False),
            ([self.cpu], "other", False, True),
            (["unknown"], None, False, True),
            ([], None, False, True),
        ):
            with self.assertRaises(ValueError):
                proof.source(groups, workers, gpu, warm, copies)

    def test_no_generation_during_gpu_preparation(self):
        job = dict(prepare_for=self.cpu, saved=300)
        proof.check(job, self.row)
        for altered in (
            dict(evaluated=14),
            dict(accepted=1),
            dict(receipt_hash=None),
            dict(side_proof=dict(self.ready, size=1024)),
        ):
            with self.assertRaises(ValueError):
                proof.check(job, dict(self.row, **altered))

    def test_no_cpu_prefix_replay(self):
        job = dict(prepared=self.move, saved=300, shared=13, prefix="a" * 64)
        row = dict(self.row, local_disk=313, evaluated=4, side_proof=self.used)
        proof.check(job, row)
        for altered in (
            dict(local_disk=300, evaluated=17),
            dict(local_disk=314, evaluated=3),
            dict(side_proof=dict(self.used, prefix="b" * 64)),
            dict(side_proof=dict(self.used, move=str(uuid.uuid4()))),
            dict(receipt_hash=None),
            dict(side_proof=None),
        ):
            with self.assertRaises(ValueError):
                proof.check(job, dict(row, **altered))

    def test_move_receipt(self):
        proof.delivery(self.delta, self.receipt)
        for k in self.receipt.keys() - {"status"}:
            altered = 2 if isinstance(self.receipt[k], int) else "wrong"
            with self.subTest(k=k), self.assertRaises(ValueError):
                proof.delivery(self.delta, dict(self.receipt, **{k: altered}))

    async def test_recovery_keeps_one_charge_identity(self):
        run = engine.Run.__new__(engine.Run)
        waiting = dict(self.receipt, status="held", charged_cc=0)
        with (
            patch.object(
                engine, "api", AsyncMock(side_effect=[waiting, self.receipt])
            ) as send,
            patch.object(run, "save"),
        ):
            self.delta.update(start=0)
            with self.assertRaises(engine.Pending):
                await run.settle(self.delta)
            await run.settle(self.delta)
            await run.settle(self.delta)
            self.assertEqual(len(send.await_args_list), 2)
            self.assertEqual(send.await_args_list[0], send.await_args_list[1])
            self.assertEqual(self.delta["cc"], 1)
