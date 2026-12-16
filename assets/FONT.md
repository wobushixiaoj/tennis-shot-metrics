# Rally Display SC Bold

© 2014-2021 Adobe (http://www.adobe.com/).

Rally Display SC Bold 是 [Noto Sans CJK SC Bold 2.004](https://github.com/notofonts/noto-cjk/blob/main/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-Bold.otf) 的改名字形子集，保留 GB 2312 汉字、常用符号和数字，使用 [SIL Open Font License 1.1](OFL.txt)。[上游许可](https://github.com/notofonts/noto-cjk/blob/main/Sans/LICENSE)随字体分发。本字体未包含系统专属字库。

精简上传目录保留来源和许可说明，不含 OTF 文件。预检会试用设备已有的中文字体，报告实际字形和字重。使用已获相应用途授权的系统字体，不随技能转发。可用 `TENNIS_FONT` 指定本地字库，详见[运行说明](../references/runtime.md)。

维护者可以用 fonttools 4.69.1 执行 `python tools/subset_font.py NotoSansCJKsc-Bold.otf`。脚本校验输入的 SHA-256。运行技能不需要 fonttools。生僻字可用 `TENNIS_FONT` 指定完整版。
