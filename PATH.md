# From electronic signals to reliable AI products

[Open the motion lab](https://weizechen020420-sketch.github.io/motion-relay/) · [Run the code](https://github.com/weizechen020420-sketch/motion-relay) · [Portfolio](README.md) · [中文导读](#中文导读)

My undergraduate background in electronic information engineering led me to ask what an instrument can measure. Graduate study in biomedical engineering adds a second question. How much of an apparent improvement holds up on another person? Connected devices add a third. Will the answer still be useful when a network link fails?

[![A simulated interruption shifts timely reviews from 189 to 225 and timely correct labels from 182 to 171.](motion.svg)](https://weizechen020420-sketch.github.io/motion-relay/#delivery)

## Follow one decision through the system

| Stage | Design decision | Failure to inspect |
| --- | --- | --- |
| Electronic measurement | Decode three axes at 32 Hz, keep the sensor limits visible and preserve sample order. | [Clipped input](https://weizechen020420-sketch.github.io/motion-relay/#signal) can resemble a familiar activity. A still signal may also be legitimate. |
| Biomedical engineering | Keep all trials by a person together. Fit the scaler on the other people. Calculate both trial and individual averages. | [One participant contributed 245 trials, another six](https://github.com/weizechen020420-sketch/motion-relay/blob/main/MODEL.md). Pooling hides this imbalance. |
| Applied ML | Look at which motions get confused before adding features. Keep a separate set of costs for mistakes and review. | [Cadence](https://github.com/weizechen020420-sketch/motion-relay/blob/main/CADENCE.md) resolves 73 mistakes but introduces 20. The comparison needs fresh participants. |
| Edge inference | Export a validated C header, implement the same scoring in the browser and compare decisions with Python. | [Agreement on 705 inputs](https://github.com/weizechen020420-sketch/motion-relay/blob/main/PARITY.md) says nothing about device latency or clinical validity. |
| Device networking | Store messages during an outage, bound the queue and define expiration. | [Review 31 and label 42](https://weizechen020420-sketch.github.io/motion-relay/#network) illustrate how one deadline is rescued while another is missed. |
| Backend engineering | Commit each unique event once in SQLite. Keep the original arrival time across retries. | [Drop a response after a commit](https://github.com/weizechen020420-sketch/motion-relay/blob/main/RECEIVER.md). A blind retry can otherwise double-count the event. |
| Reliability and product | Track timely correct decisions, incorrect decisions, review requests, late arrivals and losses together. | [Limited storage](https://weizechen020420-sketch.github.io/motion-relay/#delivery) makes a policy look faster while more messages disappear. |

The signal examples and clock are synthetic. The model study uses [public wrist recordings](https://doi.org/10.24432/C5PC99). The HTTP receiver is a local integration test. These personal projects use AI assistance. They do not represent work for a device maker, a hospital or a cloud provider.

## What product teams need to solve

These public engineering references motivate the experiments. The project runs independently of the named products. The examples describe product design, with no assumptions about open positions, hiring criteria or availability by country.

| Product reference | Recurring problem | What this portfolio tests | Where the analogy ends |
| --- | --- | --- | --- |
| [Garmin Health SDKs](https://developer.garmin.com/health-sdk/overview/) and [Wear OS Health Services](https://developer.android.com/health-and-fitness/health-services/compatibility) | Sensor access varies by device. Batching can separate sample time from arrival time. | [PacketLedger clock review](https://weizechen020420-sketch.github.io/packetledger/clocks.html) traces timestamp and identity conflicts. | No wearable SDK integration or measured battery cost. |
| [Apple activity classification](https://developer.apple.com/videos/play/wwdc2019/426/) and [Edge Impulse motion recognition](https://docs.edgeimpulse.com/tutorials/end-to-end/motion-recognition) | Sensor measurements need a repeatable feature transformation and a classifier that can travel to a device. | [Motion Relay](https://github.com/weizechen020420-sketch/motion-relay/blob/main/EDGE.md) keeps a common feature definition and ports the scoring logic. | The examples assume pre-cut trials and a host compiler. |
| [AWS IoT Greengrass](https://docs.aws.amazon.com/greengrass/v2/developerguide/manage-data-streams.html) and [Azure IoT Edge](https://learn.microsoft.com/en-us/azure/iot-edge/offline-capabilities) | Limited storage and intermittent uploads force decisions about priority, retention and expiry. | [Queue comparison](https://github.com/weizechen020420-sketch/motion-relay/blob/main/NETWORK.md) separates eventual delivery from useful arrival time. | The experiments simulate send slots. They do not measure provider performance. |
| [Cloudflare Queues](https://developers.cloudflare.com/queues/reference/delivery-guarantees/) | The same message may reach a consumer more than once. | [SQLite receiver](https://github.com/weizechen020420-sketch/motion-relay/blob/main/receiver.py) distinguishes identical retries from conflicting content. | The key protects the local table. Other downstream operations would need their own handling. |

## Pick an engineering track

| Team | First artifact | Follow-up experiment to discuss |
| --- | --- | --- |
| Embedded software and device QA | [C99 motion classifier](https://github.com/weizechen020420-sketch/motion-relay/blob/main/edge.c) | [WearCheck](https://weizechen020420-sketch.github.io/wearcheck/) investigates two devices that fail after a firmware change. |
| Digital health and research software | [Participant-held-out benchmark](https://weizechen020420-sketch.github.io/motion-relay/#model) | [CT reconstruction](https://github.com/weizechen020420-sketch/device-evidence-lab#4-how-many-projections-does-the-reconstruction-need) examines how acquisition settings change which filter performs best on a synthetic phantom. |
| ML evaluation and AI quality | [Threshold and review workload](https://github.com/weizechen020420-sketch/motion-relay/blob/main/MODEL.md#what-review-costs) | [ScopeBench](https://weizechen020420-sketch.github.io/scopebench/review.html#H23) follows a misleading answer back to its evidence. |
| API integration and data engineering | [Store and retry](https://github.com/weizechen020420-sketch/motion-relay/blob/main/RECEIVER.md) | [SyncClinic](https://weizechen020420-sketch.github.io/syncclinic/#restart-3) resumes an import after a partial write. |
| Cloud operations and reliability | [Delivery accounting](https://github.com/weizechen020420-sketch/motion-relay/blob/main/PIPELINE.md) | [Service Atlas](https://weizechen020420-sketch.github.io/service-atlas/) tests whether a global service average hides a regional incident. |
| International product and support engineering | [Chinese reproduction guide](https://github.com/weizechen020420-sketch/motion-relay/blob/main/GUIDE.md) | [LocaleProof](https://weizechen020420-sketch.github.io/localeproof/preview.html) checks translated UI layouts and [LiftCheck](https://weizechen020420-sketch.github.io/liftcheck/mix.html) compares support outcomes under a common case mix. |

## Three release questions

- **Should a smaller model ship?** [Check the neural network](https://weizechen020420-sketch.github.io/motion-relay/review.html#neural). The static arrays fit a 2 KiB budget only after compressing weights. A host experiment cannot establish a real board's peak memory or battery life.
- **Would the same policy win if traffic changed?** [Choose a review value](https://weizechen020420-sketch.github.io/motion-relay/review.html#orders). The simulator calculates both scores across every order. A review request may take further human effort after it arrives.
- **What can an assistant safely quote?** [Challenge the report](https://weizechen020420-sketch.github.io/motion-relay/review.html#claims). The [structured tool](https://github.com/weizechen020420-sketch/motion-relay/blob/main/CLAIMS.md) binds each allowed claim to a source, scope and denominator before returning bilingual text. The test inputs are authored.

## An asynchronous decision note

**Situation.** The simulated link returns after 20 seconds. The receiving team can review uncertain cases, while other users expect an automatic label within five seconds.

**Evidence.** The review-first policy delivers 225 review requests on time versus 189 in the original ordering. Correct on-time labels fall from 182 to 171. Wrong on-time labels drop from 44 to 39. Both policies eventually deliver all 705 messages in this scenario.

**Recommendation.** Keep FIFO for a feature whose primary measure is the number of timely correct automatic labels. Test review priority separately where the cost of delaying a review is high. Establish the actual review capacity first. Both decisions depend on the simulated traffic assumptions.

**Next checks.** The [64-order extension](https://weizechen020420-sketch.github.io/motion-relay/review.html#orders) confirms the tradeoff on both simulated links. Next, replay a measured connection trace. A firmware test would need RAM, latency and energy measurements. A model change would need a new participant group and a fresh review policy. A backend rollout would need sender restart recovery and a test with concurrent consumers.

**Reproduce the figure.** Put both checkouts in one directory, then run the following from this repository. The [chart generator](motion_chart.py) verifies denominators and reads the two policies from the saved results.

```sh
python3 -B motion_chart.py ../motion-relay --check
```

## 中文导读

本科电子信息关注设备测到了什么。生物医学工程要进一步问，换个人还能不能认准。做人工智能时，要能解释哪些动作经常混淆，什么时候应该交给人判断。做网络和后端时，还要保证设备断网后能补传、重复发送不重复入库，并单独统计迟到和丢失。

从[信号](https://weizechen020420-sketch.github.io/motion-relay/#signal)看输入，再看[模型](https://weizechen020420-sketch.github.io/motion-relay/#model)的错分表。进入[网络](https://weizechen020420-sketch.github.io/motion-relay/#network)对比第 31 条和第 42 条，最后看[整体结果](https://weizechen020420-sketch.github.io/motion-relay/#delivery)。这四步就能说明一个模型为什么需要跨专业的验证。

这里的公司名称用于说明公开产品里能看到的技术问题。项目是 AI 辅助的个人实验，真实设备性能、临床表现和线上云服务都需要单独验证。
