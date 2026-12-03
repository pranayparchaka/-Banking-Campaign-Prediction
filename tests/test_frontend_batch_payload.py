import json
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required for frontend payload tests")
def test_manager_batch_payload_adds_campaign_id_to_every_item_without_changing_admin_items():
    api_path = (ROOT / "frontend/js/api.js").as_posix()
    script = f"""
const fs = require('fs');
global.window = {{}};
global.localStorage = {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }};
global.fetch = async () => {{ throw new Error('fetch must not be called'); }};
eval(fs.readFileSync({json.dumps(api_path)}, 'utf8'));
const source = [{{customer_id: 'one'}}, {{customer_id: 'two', campaign_id: 99}}];
const manager = window.BankingApi.prepareBatchCustomers(source, 42, 'campaign_manager');
if (manager.some(item => item.campaign_id !== 42)) process.exit(1);
const admin = window.BankingApi.prepareBatchCustomers(source, null, 'admin');
if (admin[0].campaign_id !== undefined || admin[1].campaign_id !== 99) process.exit(2);
let rejected = false;
try {{ window.BankingApi.prepareBatchCustomers(source, null, 'campaign_manager'); }}
catch (error) {{ rejected = error.message.includes('Select one of your campaigns'); }}
if (!rejected) process.exit(3);
"""
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr or result.stdout
