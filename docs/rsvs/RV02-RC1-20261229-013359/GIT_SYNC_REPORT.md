> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Git synchronization · PARTIALLY_SYNCHRONIZED

|Working tree|Branch|Parent checkpoint|Local HEAD|Remote HEAD|Ahead / behind|
|---|---|---|---|---|---|
|adversarial-corpus|adversarial-corpus|bdfb188dab|bdfb188dab|bdfb188dab|0 / 0|
|haness_be|haness_be|5799b436ee|5799b436ee|5799b436ee|0 / 0|
|haness_fe|haness_fe|074fcfbe5a|074fcfbe5a|074fcfbe5a|0 / 0|
|negative-space-thingking|negative-space-thingking|bd9ae56c56|bd9ae56c56|bd9ae56c56|0 / 0|
|phonebox|phonebox|5828d7547f|5828d7547f|5828d7547f|0 / 0|
|rattel_be|rc/rattel-v02-rv02|8da287708c|07249f24a2|07249f24a2|0 / 0|
|rattel_fe|rc/rattel-v02-rv02-dashboard|686a249d40|598b6d856a|598b6d856a|0 / 0|

Hai nhánh RC cùng remote nên Dashboard có hậu tố riêng. Push thường, fetch lại, so sánh HEAD và upstream. Các nhánh RV02 được giữ nguyên. Các repo khác giữ HEAD, so trực tiếp với ls-remote. Không có merge conflict. Trạng thái worktree ghi ở SNAPSHOT_MANIFEST.json. Không đưa cache corpus lên Git.

Desktop và tools nằm ngoài Git root. Dùng [DESKTOP_TOOLS_SOURCE.zip](DESKTOP_TOOLS_SOURCE.zip), có desktop/setup-rc.ps1, build.ps1, lock và test. Không dựng repo/remote mới cho các tệp đó. Binary và raw evidence chỉ lưu local. Build và test từ workspace hoàn chỉnh, gồm các đường dẫn hỗ trợ sẵn có của RV02. Backup tại [local path]
