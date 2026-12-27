# Video Skills

`video/` 是做视频的共享 skill 组：怎么选型、怎么写解说、怎么检查配音、怎么做算法讲解片。这里的内容来自实际交付的片子和用户的逐轮意见，都按“可能公开”来写：工具路径、音色 ID、服务地址和凭据不写在这里，写在各机器 workspace 的 `skills/local/`。

## Skills

- [`video-making/`](video-making/SKILL.md) 涵盖讲解片、纪念片、数学动画、剧情动画与短视频。做动作、表演或预告时可查[按场景选择生成方法](video-making/references/scene-examples.md)，另有引擎选型、混音、审片、版权与声明。
- [`lecture-narration/`](lecture-narration/SKILL.md)：讲解片的解说怎么写。像老师在黑板边讲课，不照着屏幕念；先讲题干和设定，再讲步骤；每个关键性质配一个小例子；写完先给弱模型读，过关后再交给用户。
- [`narration-voice-qa/`](narration-voice-qa/SKILL.md)：合成配音的质检。数字和多音字的读法、每句合成几遍取哪遍、用两个识别模型听写找出读错的句子、成片里只换一句、逗号处不停顿怎么处理、句间空档，以及仍要交给用户试听的地方。
- [`algorithm-explainer-film/`](algorithm-explainer-film/SKILL.md)：算法讲解片。片子分算法和数学两部分，画面三栏固定，同一次运行看两遍，画面跟着说到的词出现，从文字稿到成片设五道关卡。

## 和其他组的关系

- 调研、核查、长稿可以交给 API 额度子代理，见 `agents/claude-code-worker-orchestration`。
- 机器本地要登记这些值：画面引擎的项目目录、ffmpeg 和无头 Chrome 的路径、TTS 客户端和默认音色、视频源码仓库的位置。写在 workspace 的 `skills/local/` 里，例如一个 `video-local` skill，再从那里指回本组。
