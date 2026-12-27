import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from clawd_pet.app import Controller
from clawd_pet.domain import Quota, Snapshot


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'CLAWD_DATA_DIR': self.temp.name})
        self.env.start()
        self.controller = Controller(self.app, SimpleNamespace(panel=False, no_network=True, screenshot=None))
        self.app.processEvents()

    def tearDown(self):
        c = self.controller
        c.timer.stop()
        c.idle_rotate.stop()
        c.pet.wander.stop()
        c.pet.animation.timer.stop()
        c.attention.close()
        c.mini.close()
        c.pairing_bubble.close()
        c.pool.shutdown(wait=True)
        c.panel.close()
        c.pet.close()
        c.deleteLater()
        self.app.processEvents()
        self.env.stop()
        self.temp.cleanup()

    def test_click_opens_compact_panel_and_escape_closes(self):
        c = self.controller
        QTest.mouseClick(c.pet, Qt.LeftButton, pos=QPoint(60, 60))
        self.app.processEvents()
        self.assertTrue(c.panel.isVisible())
        self.assertEqual(c.panel.width(), 340)
        QTest.keyClick(c.panel, Qt.Key_Escape)
        QTest.qWait(220)
        self.assertFalse(c.panel.isVisible())

    def test_right_click_settings_and_return_to_quotas(self):
        c = self.controller
        with patch('clawd_pet.install.set_autostart') as save_startup:
            QTest.mouseClick(c.pet, Qt.RightButton, pos=QPoint(60, 60))
            QTest.qWait(220)
            self.assertTrue(c.panel.options.isVisible())
            self.assertTrue(c.panel.settings.isChecked())
            self.assertFalse(c.panel.cards['codex'].isVisible())
            self.assertEqual(c.panel.scroll.verticalScrollBar().maximum(), 0)
            save_startup.assert_not_called()
            c.panel.pin.click()
            self.assertTrue(c.pet.pinned)
            c.panel.startup.click()
            save_startup.assert_called_once_with(c.panel.startup.isChecked())
            QTest.keyClick(c.panel, Qt.Key_Escape)
            self.assertTrue(c.panel.cards['codex'].isVisible())
            c.panel.settings.click()
            self.assertTrue(c.panel.pin.isChecked())
            c.panel.back.click()
            self.assertFalse(c.panel.options.isVisible())
            self.assertFalse(c.panel.settings.isChecked())
            self.assertEqual(c.panel.x() + c.panel.tail_x, c.pet.x() + 64)

    def test_settings_pair_button_shows_pairing_bubble(self):
        c = self.controller
        c.toggle_panel()
        c.panel.settings.click()
        c.panel.pair.click()
        self.assertFalse(c.panel.isVisible())
        self.assertTrue(c.pairing_bubble.isVisible())

    def test_activity_and_reset_time_are_visible_on_card(self):
        c = self.controller
        reset_at = time.time() + 3600
        c.received(Snapshot('codex', 'ok', 'Plus', [Quota('q', 'Kota', 25, reset_at)], time.time()))
        c.toggle_panel()
        card = c.panel.cards['codex']
        self.assertFalse(c.panel.landscape.isNull())
        self.assertIn(time.strftime('%H:%M', time.localtime(reset_at)), card.rows[0][3].text())
        event = {'provider': 'codex', 'session': 'test', 'created': time.time()}
        c.attention.accept({**event, 'kind': 'working'})
        self.assertTrue(card.live.isVisible())
        self.assertFalse(c.panel.cards['claude'].live.isVisible())
        c.attention.accept({**event, 'kind': 'idle'})
        self.assertFalse(card.live.isVisible())

    def test_bubble_attaches_to_body_and_follows_drag(self):
        c = self.controller
        c.toggle_panel()
        QTest.qWait(250)
        self.assertEqual(c.panel.pos(), c.panel.settled_pos)
        self.assertTrue(c.panel.tail_below)
        self.assertEqual(c.pet.y() + 44 - (c.panel.y() + c.panel.height()), 3)
        self.assertEqual(c.panel.x() + c.panel.tail_x, c.pet.x() + 64)
        c.pet.move(c.pet.pos() - QPoint(80, 20))
        self.app.processEvents()
        self.assertEqual(c.panel.x() + c.panel.tail_x, c.pet.x() + 64)
        self.assertEqual(c.pet.y() + 44 - (c.panel.y() + c.panel.height()), 3)

    def test_bubble_flips_below_pet_at_top_edge(self):
        c = self.controller
        rect = self.app.primaryScreen().availableGeometry()
        c.pet.move(rect.topLeft() + QPoint(10, 5))
        c.toggle_panel()
        QTest.qWait(250)
        self.assertFalse(c.panel.tail_below)
        self.assertEqual(c.panel.y() - (c.pet.y() + 98), 3)
        self.assertTrue(rect.contains(c.panel.geometry()))
        self.assertEqual(c.panel.x() + c.panel.tail_x, c.pet.x() + 64)

    def test_rapid_toggle_reverses_closing_animation(self):
        c = self.controller
        c.toggle_panel()
        QTest.qWait(40)
        c.toggle_panel()
        QTest.qWait(30)
        c.toggle_panel()
        QTest.qWait(250)
        self.assertTrue(c.panel.isVisible())
        self.assertFalse(c.panel.closing)
        self.assertEqual(c.panel.windowOpacity(), 1.)

    def test_three_populated_cards_fit_without_clipping(self):
        c = self.controller
        for provider in c.snapshots:
            c.received(Snapshot(provider, 'ok', 'Pro', [Quota('5h', '5 saatlik', 25, time.time()+3600),
                                                      Quota('week', 'Haftalık', 100, time.time()+86400)], time.time()))
        c.toggle_panel()
        self.app.processEvents()
        c.panel.fit_content()
        self.app.processEvents()
        self.assertLessEqual(c.panel.height(), 590)
        self.assertEqual(c.panel.scroll.verticalScrollBar().maximum(), 0)
        for card in c.panel.cards.values():
            self.assertEqual(len(card.rows), 2)
            self.assertGreater(card.height(), 100)

    def test_disabled_quota_is_dash_and_empty_bar(self):
        card = self.controller.panel.cards['antigravity']
        card.update_snapshot(Snapshot('antigravity', 'ok', quotas=[Quota('5h', '5 saatlik', 0, disabled=True)], fetched_at=time.time()))
        _, percentage, bar, reset, _ = card.rows[0]
        self.assertEqual(percentage.text(), '—')
        self.assertEqual(bar.value(), 0)
        self.assertEqual(reset.text(), 'Geçici olarak pasif')

    def test_offline_preserves_last_measurement_auth_clears_it(self):
        c = self.controller
        c.received(Snapshot('codex', 'ok', 'plus', [Quota('q', 'Kota', 25)], time.time()))
        c.received(Snapshot('codex', 'offline', message='Bağlantı yok'))
        self.assertEqual(c.snapshots['codex'].quotas[0].remaining, 75)
        self.assertTrue(c.snapshots['codex'].stale())
        c.received(Snapshot('codex', 'auth'))
        self.assertEqual(c.snapshots['codex'].quotas, [])

    def test_pinning_blocks_drag_and_walk_but_click_still_opens_panel(self):
        c = self.controller
        pet = c.pet
        c.attention.accept({'provider': 'codex', 'session': 'pin', 'kind': 'working', 'created': time.time()})
        pet.take_walk()
        self.assertTrue(pet.animation.walking)
        c.set_pinned(True)
        position = pet.pos()
        self.assertFalse(pet.animation.walking)
        self.assertFalse(pet.wander.isActive())
        start, end = QPoint(80, 75), QPoint(46, 55)
        QTest.mousePress(pet, Qt.LeftButton, pos=start)
        QTest.mouseMove(pet, end)
        QTest.mouseRelease(pet, Qt.LeftButton, pos=end)
        pet.take_walk()
        self.assertEqual(pet.pos(), position)
        self.assertFalse(c.panel.isVisible())
        self.assertFalse(pet.wander.isActive())
        QTest.mouseClick(pet, Qt.LeftButton, pos=start)
        self.assertTrue(c.panel.isVisible())
        c.panel.hide()
        c.set_pinned(False)
        self.assertTrue(pet.wander.isActive())
        QTest.mousePress(pet, Qt.LeftButton, pos=start)
        QTest.mouseMove(pet, end)
        QTest.mouseRelease(pet, Qt.LeftButton, pos=start)
        self.assertEqual(pet.pos(), position + end - start)
        self.assertFalse(c.panel.isVisible())

    def test_size_limits_reset_and_persisted_pin(self):
        from clawd_pet.app import Pet
        from clawd_pet.storage import Store
        c = self.controller
        initial = c.pet.pos()
        c.toggle_panel(settings=True)
        c.panel.pin.click()
        self.assertFalse(c.panel.smaller.isEnabled())
        self.assertEqual(c.panel.size_value.text(), '%100')
        for _ in range(7):
            c.panel.larger.click()
        self.assertFalse(c.panel.larger.isEnabled())
        self.assertEqual(c.panel.size_value.text(), '%250')
        self.assertEqual((c.pet.width(), c.pet.height()), (560, 270))
        self.assertEqual(c.pet.display_frame.size(), c.pet.size())
        self.assertTrue(self.app.primaryScreen().availableGeometry().contains(c.pet.geometry()))
        self.assertEqual(c.panel.tail_x + c.panel.settled_pos.x(), c.pet.x() + 160)
        stored = Store()
        self.assertEqual(stored.settings['size_percent'], 250)
        self.assertTrue(stored.settings['pinned'])
        restored = Pet(SimpleNamespace(store=stored, panel=SimpleNamespace(isVisible=lambda: False)))
        try:
            self.assertEqual(restored.size(), c.pet.size())
            self.assertEqual(restored.pos(), c.pet.pos())
            self.assertTrue(restored.pinned)
            self.assertFalse(restored.wander.isActive())
        finally:
            restored.close()
            restored.deleteLater()
        c.panel.smaller.click()
        self.assertEqual(c.pet.size_percent, 225)
        c.panel.size_value.click()
        self.assertEqual(c.pet.size(), c.pet.animation.frame.size())
        self.assertEqual(c.pet.pos(), initial)
        self.assertEqual(Store().settings['size_percent'], 100)

    def test_resizing_keeps_feet_and_aligns_all_bubbles(self):
        c = self.controller
        c.pet.move(QPoint(130, 480))
        c.set_pinned(True)
        feet = c.pet.pos() + QPoint(64, 98)
        c.set_pet_size(200)
        self.assertEqual(c.pet.pos() + QPoint(128, 196), feet)
        c.toggle_panel()
        QTest.qWait(220)
        self.assertEqual(c.panel.x() + c.panel.tail_x, feet.x())
        self.assertEqual(c.panel.y() + c.panel.height(), c.pet.y() + 88 - 3)
        c.panel.hide()
        for bubble in (c.mini, c.pairing_bubble):
            bubble.follow_pet(c.pet.pos())
            self.assertEqual(bubble.x() + bubble.tail_x, feet.x())
            self.assertEqual(bubble.y() + bubble.height(), c.pet.y() + 88 - 2)
        c.set_pet_size(10)
        self.assertEqual(c.pet.size_percent, 100)
        self.assertEqual(c.pet.pos(), QPoint(130, 480))

    def test_sleep_pin_fullscreen_and_screen_bounds(self):
        c = self.controller
        self.assertEqual(c.pet.animation.state, 'sleeping')
        c.set_pinned(True)
        before = c.pet.pos()
        c.pet.take_walk()
        self.assertEqual(c.pet.pos(), before)
        c.fullscreen_changed(True)
        self.assertFalse(c.pet.isVisible())
        c.fullscreen_changed(False)
        self.assertTrue(c.pet.isVisible())
        c.pet.move(-10000, -10000)
        c.pet.keep_on_screen()
        self.assertTrue(self.app.primaryScreen().availableGeometry().contains(c.pet.geometry()))

    def test_original_animation_has_transparent_background(self):
        movie = self.controller.pet.animation
        from clawd_pet.visuals import clip
        self.assertGreater(len(clip('idle-doze')[0]), 1)
        self.assertFalse(movie.frame.isNull())
        image = movie.frame.toImage()
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        self.assertGreater(image.pixelColor(60, 60).alpha(), 0)

    def test_animation_clips_keep_timing_transparency_and_fit(self):
        from clawd_pet.visuals import clip, clip_frame
        for name in ('idle', 'idle-yawn', 'idle-doze', 'ask', 'thinking'):
            frames, ends, duration = clip(name)
            self.assertGreater(duration, 0)
            self.assertEqual(clip_frame(name, duration/1000), frames[0])
            for frame in frames:
                self.assertEqual((frame.width(), frame.height()), (192, 64))
                self.assertEqual(frame.pixelColor(0, 0).alpha(), 0)
        self.assertEqual(clip('idle-yawn')[2], 1200)
        self.assertEqual(clip_frame('idle-yawn', .59), clip('idle-yawn')[0][0])
        self.assertEqual(clip_frame('idle-yawn', .61), clip('idle-yawn')[0][1])

    def test_walking_animates_only_during_movement_and_attention_interrupts(self):
        c = self.controller
        c.pet.take_walk()
        self.assertFalse(c.pet.animation.walking)
        event = {'provider': 'claude', 'session': 'walk', 'created': time.time()-1}
        c.attention.accept({**event, 'kind': 'working'})
        c.pet.take_walk()
        self.assertTrue(c.pet.animation.walking)
        c.attention.accept({**event, 'kind': 'permission'})
        self.assertFalse(c.pet.animation.walking)
        self.assertEqual(c.pet.animation.state, 'attention')
        c.attention.accept({**event, 'kind': 'idle'})
        self.assertEqual(c.pet.animation.state, 'sleeping')
        self.assertTrue(c.pet.animation.yawn)

    def test_login_starts_background_thread(self):
        with patch('clawd_pet.app.threading.Thread') as thread:
            self.controller.login('claude')
            thread.return_value.start.assert_called_once()

    def test_automatic_rest_attention_and_mini_bubble(self):
        c = self.controller
        self.assertFalse(hasattr(c, 'tray'))
        self.assertFalse(hasattr(c.panel, 'sleep'))
        event = {'provider': 'claude', 'session': 'test', 'call': 'a', 'created': time.time()-1}
        c.attention.accept({**event, 'kind': 'working'})
        self.assertEqual(c.pet.animation.state, 'idle')
        c.attention.accept({**event, 'kind': 'permission'})
        self.assertEqual(c.pet.animation.state, 'attention')
        self.assertTrue(c.mini.isVisible())
        self.assertLess(c.mini.geometry().bottom(), c.pet.y()+44)
        c.attention.accept({**event, 'kind': 'idle'})
        self.assertEqual(c.pet.animation.state, 'sleeping')
        self.assertFalse(c.mini.isVisible())

    def test_panel_open_and_expired_windows_do_not_bypass_schedule(self):
        c = self.controller
        for provider in c.snapshots:
            c.received(Snapshot(provider, 'ok', quotas=[Quota('old', 'Kota', 100, time.time()-10)], fetched_at=time.time()))
        c.args.no_network = False
        with patch.object(c.pool, 'submit') as submit:
            c.toggle_panel()
            c.tick()
            c.refresh(force=True)
            submit.assert_not_called()

    def test_unavailable_does_not_ask_for_login_or_erase_measurements(self):
        c = self.controller
        stamp = time.time() - 50
        c.received(Snapshot('claude', 'ok', 'pro', [Quota('a', 'Kota', 45)], stamp))
        c.received(Snapshot('claude', 'unavailable', fetched_at=time.time()))
        self.assertEqual(c.snapshots['claude'].fetched_at, stamp)
        self.assertEqual(c.snapshots['claude'].quotas[0].remaining, 55)
        self.assertTrue(c.panel.cards['claude'].connect_button.isHidden())

    def test_external_login_unlocks_only_affected_service(self):
        c = self.controller
        with patch('clawd_pet.app.session_stamp', return_value=(1,)):
            c.received(Snapshot('codex', 'auth'))
        c.received(Snapshot('claude', 'rate_limited', retry_at=time.time()+7200))
        c.received(Snapshot('antigravity', 'ok'))
        c.args.no_network = False
        with patch('clawd_pet.app.session_stamp', return_value=(2,)), patch.object(c.pool, 'submit') as submit:
            c.refresh()
            submit.assert_not_called()
            with patch('time.time', return_value=time.time()+3):
                c.refresh()
            self.assertEqual(submit.call_count, 1)
            self.assertEqual(submit.call_args.args[1], 'codex')

    def test_rate_limit_keeps_last_measurement_and_blocks_manual_requests(self):
        c = self.controller
        c.received(Snapshot('claude', 'ok', 'pro', [Quota('q', 'Kota', 40)], time.time()))
        c.received(Snapshot('claude', 'rate_limited', retry_at=time.time()+7200))
        self.assertEqual(c.snapshots['claude'].quotas[0].remaining, 60)
        self.assertIn('Güncelleme bekliyor', c.panel.cards['claude'].note.text())
        self.assertFalse(c.schedule.ready('claude', force=True))


if __name__ == '__main__':
    unittest.main()
