// Desktop check of the ImGui 1.92 texture-carrier idea used by quickStart
// v1.9 on Forge builds whose forge_graphics_registerTexture is a stub.
// Uses the exact ImGui sources shipped in the installed Android port source.
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "imgui.h"
#include "imgui_internal.h"

int main()
{
    IMGUI_CHECKVERSION();
    ImGui::CreateContext();
    ImGuiIO &io = ImGui::GetIO();
    io.DisplaySize = ImVec2(1280.0f, 720.0f);
    io.DeltaTime = 1.0f / 60.0f;
    io.BackendFlags |= ImGuiBackendFlags_RendererHasTextures;

    // Let the default font atlas come up as the backend would.
    ImGui::NewFrame();
    ImGui::EndFrame();

    bool ok = true;
    ImFontAtlas *atlas = NULL;
    ImTextureData *tex = NULL;
    unsigned char *owned_pixels = NULL;

    // Like forge_onImGuiFreeRender: create the carrier in the middle of a frame.
    ImGui::NewFrame();
    atlas = IM_NEW(ImFontAtlas)();
    ImFontAtlasRect rect;
    ImFontAtlasRectId rect_id = atlas->AddCustomRect(1, 1, &rect);
    if (rect_id < 0) {
        printf("AddCustomRect failed\n");
        ok = false;
    }
    tex = atlas->TexData;
    if (!tex) {
        printf("no TexData after AddCustomRect\n");
        ok = false;
    } else {
        printf("initial atlas texture: %dx%d status=%d\n", tex->Width, tex->Height, (int)tex->Status);
        tex->DestroyPixels();
        owned_pixels = (unsigned char *)IM_ALLOC(640 * 360 * 4);
        memset(owned_pixels, 0xAB, 640 * 360 * 4);
        tex->Width = 640;
        tex->Height = 360;
        tex->BytesPerPixel = 4;
        tex->Pixels = owned_pixels;
        tex->UsedRect = {0, 0, 640, 360};
        tex->UpdateRect = {0, 0, 640, 360};
        tex->UseColors = true;
        tex->SetStatus(ImTextureStatus_WantCreate);
        ImGui::RegisterFontAtlas(atlas);

        ImDrawList *dl = ImGui::GetForegroundDrawList();
        ImTextureRef ref;
        ref._TexData = tex;
        ref._TexID = ImTextureID_Invalid;
        dl->AddImage(ref, ImVec2(0.0f, 0.0f), ImVec2(1280.0f, 720.0f));
    }
    ImGui::Render();
    ImDrawData *dd = ImGui::GetDrawData();

    bool found = false;
    if (dd->Textures) {
        for (int i = 0; i < dd->Textures->Size; i++) {
            ImTextureData *t = (*dd->Textures)[i];
            printf("texture %d: %dx%d fmt=%d status=%d id=%llx pixels=%p ours=%d\n", i, t->Width, t->Height,
                   (int)t->Format, (int)t->Status, (unsigned long long)t->TexID, (void *)t->Pixels, t == tex);
            if (t == tex) {
                found = true;
                ok = ok && t->Width == 640 && t->Height == 360 && t->Pixels == owned_pixels;
            }
        }
    }
    printf("carrier texture in draw data textures: %d\n", found);
    ok = ok && found;

    // Simulate the Vulkan backend after it creates the descriptor set.
    if (tex) {
        tex->SetTexID((ImTextureID)0x1234567890ABCDEFull);
        tex->SetStatus(ImTextureStatus_OK);
    }
    bool cmd_ok = false;
    for (int i = 0; i < dd->CmdLists.Size; i++) {
        ImDrawList *l = dd->CmdLists[i];
        for (int j = 0; j < l->CmdBuffer.Size; j++) {
            ImDrawCmd &cmd = l->CmdBuffer[j];
            if (cmd.TexRef._TexData == tex && cmd.GetTexID() == (ImTextureID)0x1234567890ABCDEFull)
                cmd_ok = true;
        }
    }
    printf("draw command resolves carrier TexData->TexID: %d\n", cmd_ok);
    ok = ok && cmd_ok;

    // The atlas is fixed to this context (OwnerContext NULL): later frames
    // must still carry its texture in PlatformIO.Textures and ImGui must not
    // try to rebuild or grow it.
    for (int n = 0; n < 3; n++) {
        ImGui::NewFrame();
        ImGui::Render();
        ImDrawData *dd2 = ImGui::GetDrawData();
        bool found2 = false;
        if (dd2->Textures)
            for (int i = 0; i < dd2->Textures->Size; i++)
                if ((*dd2->Textures)[i] == tex)
                    found2 = true;
        printf("frame %d includes carrier texture: %d\n", n + 2, found2);
        ok = ok && found2;
    }

    ImGui::DestroyContext();
    printf(ok ? "IMGUI CARRIER TEST PASSED\n" : "IMGUI CARRIER TEST FAILED\n");
    return ok ? 0 : 1;
}
