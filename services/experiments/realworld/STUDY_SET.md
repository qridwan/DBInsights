# Real-world validation: the 30 repositories of the study set

The 30 open-source Prisma/PostgreSQL repositories analyzed in the real-world validation of the DBInsight project report (Chapter 4). They were selected by the protocol in [PROTOCOL.md](PROTOCOL.md); every examined candidate and its decision are recorded in [CANDIDATES.md](CANDIDATES.md).

Each repository was analyzed at the commit shown, with the repository-based layers only (static ORM analysis and the declared schema). *Models* is the number of models in the schema, *Prisma operations* is the number of Prisma calls the analyzer located, and *Findings* is the number of findings it reported.

| No. | Repository | Commit | Models | Prisma operations | Findings |
|---:|---|---|---:|---:|---:|
| 1 | [AstorisTheBrave/Rostra](https://github.com/AstorisTheBrave/Rostra/tree/6a7e5ec) | `6a7e5ec` | 65 | 251 | 34 |
| 2 | [ChrisDANG-data/Household-Finance-AI](https://github.com/ChrisDANG-data/Household-Finance-AI/tree/0ddf797) | `0ddf797` | 11 | 6 | 4 |
| 3 | [DenGian/concord](https://github.com/DenGian/concord/tree/b9ba781) | `b9ba781` | 7 | 46 | 2 |
| 4 | [FurlPay/furlpay-bot](https://github.com/FurlPay/furlpay-bot/tree/5c2034a) | `5c2034a` | 55 | 907 | 154 |
| 5 | [Hereetria/shearcraft-booking](https://github.com/Hereetria/shearcraft-booking/tree/993dfa4) | `993dfa4` | 8 | 0 | 0 |
| 6 | [JENILP07/srsm_service-request-management-system](https://github.com/JENILP07/srsm_service-request-management-system/tree/1f3ed2a) | `1f3ed2a` | 13 | 26 | 10 |
| 7 | [JonathanSolvesProblems/bloom](https://github.com/JonathanSolvesProblems/bloom/tree/c27fecd) | `c27fecd` | 6 | 88 | 8 |
| 8 | [KatkamKoushik/guardai](https://github.com/KatkamKoushik/guardai/tree/75108e6) | `75108e6` | 8 | 23 | 6 |
| 9 | [MuratOfficial/pathlogs](https://github.com/MuratOfficial/pathlogs/tree/6f6e4ab) | `6f6e4ab` | 31 | 397 | 92 |
| 10 | [Praashh/Helix](https://github.com/Praashh/Helix/tree/8ac6c22) | `8ac6c22` | 4 | 31 | 6 |
| 11 | [Shramkoweb/Portfolio](https://github.com/Shramkoweb/Portfolio/tree/d59380c) | `d59380c` | 2 | 7 | 3 |
| 12 | [Yuceldayan/academix-2.0](https://github.com/Yuceldayan/academix-2.0/tree/1707604) | `1707604` | 8 | 41 | 0 |
| 13 | [ahmedabbas52233-a11y/NexMart](https://github.com/ahmedabbas52233-a11y/NexMart/tree/ce6b8f5) | `ce6b8f5` | 11 | 86 | 17 |
| 14 | [albincsergo/mentat-markets](https://github.com/albincsergo/mentat-markets/tree/cdec769) | `cdec769` | 31 | 30 | 8 |
| 15 | [baiwumm/vue3-admin](https://github.com/baiwumm/vue3-admin/tree/9dc1161) | `9dc1161` | 10 | 0 | 0 |
| 16 | [bhanu87777/StockPilot-Inventory-Management-System](https://github.com/bhanu87777/StockPilot-Inventory-Management-System/tree/436e8ab) | `436e8ab` | 17 | 164 | 82 |
| 17 | [bhavinvirani/habit-tracker-with-openclaw](https://github.com/bhavinvirani/habit-tracker-with-openclaw/tree/c9fff47) | `c9fff47` | 19 | 330 | 156 |
| 18 | [calcom/cal.diy](https://github.com/calcom/cal.diy/tree/54343aa) | `54343aa` | 100 | 488 | 134 |
| 19 | [erarbazansari/strikes-community](https://github.com/erarbazansari/strikes-community/tree/034efa7) | `034efa7` | 7 | 0 | 0 |
| 20 | [fletchertyler914/food-delivery](https://github.com/fletchertyler914/food-delivery/tree/8108d41) | `8108d41` | 9 | 11 | 4 |
| 21 | [haakonhelmenrusas/Bueboka-website](https://github.com/haakonhelmenrusas/Bueboka-website/tree/060b8e0) | `060b8e0` | 14 | 104 | 36 |
| 22 | [ibam28/erp-automation-platform](https://github.com/ibam28/erp-automation-platform/tree/08e2232) | `08e2232` | 19 | 13 | 0 |
| 23 | [kamenarov/krawlify-app](https://github.com/kamenarov/krawlify-app/tree/99283a1) | `99283a1` | 9 | 77 | 17 |
| 24 | [mike840609/assets_tracker](https://github.com/mike840609/assets_tracker/tree/fec013a) | `fec013a` | 20 | 109 | 18 |
| 25 | [mohammed-bahumaish/prisma-editor](https://github.com/mohammed-bahumaish/prisma-editor/tree/fdd40d4) | `fdd40d4` | 6 | 6 | 0 |
| 26 | [pdovhomilja/nextcrm-app](https://github.com/pdovhomilja/nextcrm-app/tree/b46b563) | `b46b563` | 84 | 994 | 284 |
| 27 | [pphilfre/markup](https://github.com/pphilfre/markup/tree/4f4000b) | `4f4000b` | 8 | 42 | 4 |
| 28 | [riigait/ims](https://github.com/riigait/ims/tree/969256b) | `969256b` | 25 | 439 | 142 |
| 29 | [samwduncan/RowLab](https://github.com/samwduncan/RowLab/tree/2c8ecf6) | `2c8ecf6` | 74 | 0 | 0 |
| 30 | [sixP-NaraKa/chatty](https://github.com/sixP-NaraKa/chatty/tree/012eee3) | `012eee3` | 8 | 0 | 0 |
| | **Total** | | | **4,716** | **1,221** |
